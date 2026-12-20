"""Run the full analysis and write JSON results (consumed by the dashboard and the AWS API)."""
import json
from pathlib import Path

import numpy as np
import pandas as pd

from src.analysis.episodes import find_episodes
from src.analysis.relationships import conditional_bins, seasonal_summary, spearman_table
from src.attribution.fires import daily_fire_features, filter_fires
from src.config import PM25_NAAQS_24H, PM25_VERY_POOR, season_of
from src.models.baseline import FIRE, METEO, evaluate
from src.preprocessing.meteo import daily_meteo_ist, load_meteo_hourly
from src.provenance import sha256_file

LIMITATIONS = [
    "Results are associations in observational data; they do not establish causation.",
    "Fire counts upwind of Delhi are potential source indicators, not source apportionment.",
    "The 'upwind' sector uses the daily mean wind at a single point; it is not a trajectory.",
    "PM2.5 is the city-wide mean of available monitors; station coverage varies over time.",
    "Meteorology is reanalysis at one grid point, not measured at monitors.",
    "Satellite fire detections miss small, short-lived and cloud-obscured fires.",
    "No chemical speciation is used, so secondary aerosol formation is not quantified.",
]


def _clean(obj):
    """Make objects JSON-safe: NaN -> None, Timestamps -> ISO strings."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, pd.DataFrame):
        return _clean(obj.to_dict(orient="records"))
    if isinstance(obj, (pd.Timestamp,)):
        return obj.strftime("%Y-%m-%d")
    if isinstance(obj, (np.floating, float)):
        return None if not np.isfinite(obj) else float(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    return obj


def _write(results_dir: Path, name: str, obj) -> None:
    (results_dir / f"{name}.json").write_text(json.dumps(_clean(obj), indent=1), encoding="utf-8")


def _missing_ranges(dates: pd.Series, missing: pd.Series) -> list:
    """Contiguous calendar ranges (as [start, end, n_days]) where `missing` is True."""
    d = pd.DataFrame({"date": dates.values, "m": missing.values}).sort_values("date")
    gap_break = d["date"].diff() != pd.Timedelta(days=1)
    run = ((d["m"] != d["m"].shift()) | gap_break).cumsum()
    out = []
    for _, g in d[d["m"]].groupby(run[d["m"]]):
        out.append([str(g["date"].min().date()), str(g["date"].max().date()), int(len(g))])
    return out


def _coverage(aq: pd.DataFrame, met: pd.DataFrame, df: pd.DataFrame, features: list) -> dict:
    """Explicit accounting of overlap and of what each variable excludes."""
    aq_valid = aq.dropna(subset=["pm25"])
    overlap = df.dropna(subset=["pm25"])
    cov = {
        "aq_valid_days": int(len(aq_valid)),
        "aq_range": [str(aq["date"].min().date()), str(aq["date"].max().date())],
        "meteo_days": int(len(met)),
        "meteo_range": [str(met["date"].min().date()), str(met["date"].max().date())],
        "overlap_days_with_valid_pm25": int(len(overlap)),
        "aq_valid_days_without_meteo": int(len(aq_valid) - len(overlap)),
        "feature_availability": {
            f: {"n_valid": int(overlap[f].notna().sum()),
                "n_excluded": int(overlap[f].isna().sum())} for f in features if f in overlap.columns},
    }
    if "pblh_mean" in met.columns:
        cov["pblh_missing_ranges_in_meteo"] = _missing_ranges(met["date"], met["pblh_mean"].isna())
        cov["pblh_note"] = ("Daily PBLH and ventilation are NaN on days with fewer than "
                            "20 valid hourly PBLH values; they are never imputed. Every analysis using "
                            "pblh_mean or ventilation therefore excludes those days (see n per result "
                            "and feature_availability).")
    else:
        cov["pblh_note"] = "No boundary_layer_height column in the meteorology file."
    return cov


def run_analysis(city_daily_csv, meteo_csv, results_dir, fires_csv=None, pblh_fill_csv=None) -> dict:
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    aq = pd.read_csv(city_daily_csv, parse_dates=["date"])
    hourly = load_meteo_hourly(meteo_csv, pblh_fill_csv)
    pblh_fill = hourly.attrs.get("pblh_fill")
    met = daily_meteo_ist(hourly)
    df = aq.merge(met, on="date", how="inner")
    if df.empty:
        raise ValueError("No overlapping dates between air-quality and meteorology data.")
    df["season"] = df["date"].dt.month.map(season_of)
    df["is_winter"] = df["season"] == "winter"

    used_fires = False
    if fires_csv and Path(fires_csv).exists():
        fires = filter_fires(pd.read_csv(fires_csv))
        if len(fires):
            df = df.merge(daily_fire_features(fires, met), on="date", how="left")
            used_fires = True

    features = [c for c in METEO + FIRE if c in df.columns]
    valid = df.dropna(subset=["pm25"])
    summary = {
        "date_range": [str(df["date"].min().date()), str(df["date"].max().date())],
        "n_days_total": int(len(df)), "n_days_with_pm25": int(len(valid)),
        "pm25_mean": float(valid["pm25"].mean()), "pm25_max": float(valid["pm25"].max()),
        "has_pblh": "pblh_mean" in df.columns, "has_fires": used_fires,
        "thresholds": {"naaqs_24h": PM25_NAAQS_24H, "very_poor": PM25_VERY_POOR},
        "coverage": _coverage(aq, met, df, features),
        "pblh_fill": pblh_fill or {"used": False, "note": "No CDS PBLH file; Open-Meteo PBLH only."},
        "limitations": LIMITATIONS,
    }
    _write(results_dir, "summary", summary)
    _write(results_dir, "seasonal", seasonal_summary(valid, "pm25", PM25_NAAQS_24H))

    corr = {"all": spearman_table(valid, "pm25", features),
            "winter": spearman_table(valid[valid["is_winter"]], "pm25", features),
            "non_winter": spearman_table(valid[~valid["is_winter"]], "pm25", features)}
    _write(results_dir, "correlations", corr)

    cond = [conditional_bins(valid, c, "pm25") for c in ("ventilation", "wind_speed_mean", "fires_upwind")
            if c in valid.columns]
    _write(results_dir, "conditional", pd.concat(cond) if cond else pd.DataFrame())

    eps = find_episodes(valid.set_index("date")["pm25"], PM25_VERY_POOR, min_days=3)
    if len(eps):
        extra = []
        for _, e in eps.iterrows():
            w = df[(df["date"] >= e["start"]) & (df["date"] <= e["end"])]
            row = {c: float(w[c].mean()) for c in ("wind_speed_mean", "pblh_mean", "ventilation",
                                                    "temp_mean", "rh_mean", "fires_upwind")
                   if c in w.columns and w[c].notna().any()}
            if "pblh_mean" in w.columns:
                row["pblh_days_available"] = int(w["pblh_mean"].notna().sum())
            extra.append(row)
        eps = pd.concat([eps.reset_index(drop=True), pd.DataFrame(extra)], axis=1)
    _write(results_dir, "episodes", eps)

    _write(results_dir, "model", evaluate(valid))
    keep = ["date", "pm25", "season"] + [c for c in features + ["wind_dir_mean"] if c in df.columns]
    _write(results_dir, "timeseries", df[keep])
    inputs = {"city_daily_csv": str(city_daily_csv), "meteo_csv": str(meteo_csv)}
    if used_fires:
        inputs["fires_csv"] = str(fires_csv)
    if pblh_fill is not None:
        inputs["pblh_fill_csv"] = str(pblh_fill_csv)
    _write(results_dir, "run_manifest", {
        "inputs": {k: {"path": v, "sha256": sha256_file(v)} for k, v in inputs.items()},
        "n_days_merged": int(len(df)), "has_fires": used_fires})
    return summary
