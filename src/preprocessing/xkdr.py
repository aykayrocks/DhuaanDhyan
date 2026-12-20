"""Turn raw XKDR monthly CSVs into a defensible daily Delhi-wide PM2.5 series (with provenance).

Reuses clean_air_quality / station_daily / city_daily from airquality.py; this module only adds
schema validation for the XKDR long format and the provenance bookkeeping.
"""
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from src.ingestion.xkdr import BASE, SOURCE_CPCB
from src.preprocessing.airquality import city_daily, clean_air_quality, station_daily
from src.provenance import REAL_ORIGIN

# XKDR documents collected_at / station_id / parameter_name / value (bulk schema). Other spellings
# are accepted only for the same concept; anything unrecognised fails loudly with the column list.
COLS = {"timestamp": ["collected_at", "timestamp", "datetime"],
        "station": ["station_id", "station"],
        "parameter": ["parameter_name", "parameter"],
        "value": ["value"], "unit": ["unit", "units", "unit_name"],
        "source": ["source", "source_name"], "city": ["city_name", "city"]}
EMBASSY_PREFIX = "DS"  # US Embassy ids look like DS1010001; CPCB ids like site_103


def _find(df, key):
    for c in COLS[key]:
        if c in df.columns:
            return c
    return None


def _norm_unit(u: str) -> str:
    return str(u).strip().lower().replace("µ", "u").replace("μ", "u").replace("³", "3").replace(" ", "")


def load_raw_months(raw_dir) -> pd.DataFrame:
    files = sorted(Path(raw_dir).glob("measurements_pm25_*.csv"))
    if not files:
        raise FileNotFoundError(f"No measurements_pm25_*.csv in {raw_dir}. Run fetch-xkdr first.")
    parts = [pd.read_csv(f, low_memory=False).assign(_file=f.name) for f in files]
    return pd.concat([p for p in parts if len(p)], ignore_index=True)


def normalize_pm25(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Validate schema/source/units; return standard [timestamp, station, pm25] and notes."""
    c = {k: _find(raw, k) for k in COLS}
    missing = [k for k in ("timestamp", "station", "value") if c[k] is None]
    if missing:
        raise ValueError(f"Unrecognised XKDR schema; missing {missing}. Columns: {list(raw.columns)}")
    notes = {"columns": list(raw.columns), "mapped": {k: v for k, v in c.items() if v}}
    df = raw
    if c["parameter"]:
        keep = df[c["parameter"]].astype(str).str.upper().str.replace("_", "").isin({"PM2.5", "PM25"})
        notes["rows_dropped_non_pm25"] = int((~keep).sum())
        df = df[keep]
    else:
        notes["parameter_column"] = "absent; relied on the parameter=PM2.5 request filter"
    if c["source"]:
        bad = sorted(set(df[c["source"]].dropna().astype(str)) - {SOURCE_CPCB})
        if bad:
            raise ValueError(f"Non-CPCB sources present: {bad}. Refusing to mix networks.")
    st = df[c["station"]].astype(str)
    if st.str.upper().str.startswith(EMBASSY_PREFIX).any():
        raise ValueError("US Embassy-style station ids (DS...) found; refusing to mix with CPCB.")
    if c["unit"]:
        units = {_norm_unit(u) for u in df[c["unit"]].dropna().unique()}
        notes["units_seen"] = sorted(units)
        if units - {"ug/m3"}:
            raise ValueError(f"Unexpected PM2.5 units {sorted(units)}; expected ug/m3.")
    else:
        notes["unit"] = "no unit column; assumed ug/m3 (XKDR documents harmonised units)"
    out = pd.DataFrame({"timestamp": df[c["timestamp"]], "station": st, "pm25": df[c["value"]]})
    return out, notes


def _stuck_share(clean: pd.DataFrame, run_len: int = 24) -> float:
    d = clean.dropna(subset=["pm25"]).sort_values(["station", "timestamp"])
    if d.empty:
        return 0.0
    same_station = d["station"].eq(d["station"].shift())
    same_value = d["pm25"].eq(d["pm25"].shift())
    one_hour = d.groupby("station")["timestamp"].diff().eq(pd.Timedelta(hours=1))
    new_run = ~(same_station & same_value & one_hour)
    run_id = new_run.cumsum()
    sizes = d.groupby(run_id)["pm25"].transform("size")
    return float((sizes >= run_len).mean())


def build_daily(clean: pd.DataFrame, start: str, end: str, min_stations: int = 5, min_hours: int = 16):
    """Returns (city_daily_df, station_daily_df, provenance-parts). Missing days stay NaN."""
    stn = station_daily(clean, "pm25", hourly=True, min_hours=min_hours)
    city = city_daily(stn, "pm25", min_stations=min_stations)
    valid_stn = stn.dropna(subset=["pm25"])
    city = city.merge(valid_stn.groupby("date")["n_obs"].sum().rename("n_valid_hours").reset_index(),
                      on="date", how="left")
    city = city.merge(stn.groupby("date").size().rename("n_stations_any_obs").reset_index(),
                      on="date", how="left")
    full = pd.DataFrame({"date": pd.date_range(start, end, freq="D")})
    city = full.merge(city, on="date", how="left")
    for col in ("n_stations", "n_valid_hours", "n_stations_any_obs"):
        city[col] = city[col].fillna(0).astype(int)  # counts only; PM2.5 itself is NEVER filled
    city["valid_day"] = city["pm25"].notna()
    return city, stn


def make_provenance(clean, report, notes, city, stn, start, end, min_stations, min_hours, manifest=None):
    valid = city[city["valid_day"]]
    sens = {}
    for k in (1, 3, 5, 8, 10):
        sens[k] = int((stn.dropna(subset=["pm25"]).groupby("date").size() >= k).sum())
    span = clean.dropna(subset=["pm25"]).groupby("station")["timestamp"].agg(["min", "max", "count"])
    stations = []
    for s, row in span.iterrows():
        expected = int((row["max"] - row["min"]) / pd.Timedelta(hours=1)) + 1
        stations.append({"station": s, "first": str(row["min"]), "last": str(row["max"]),
                         "n_valid_hours": int(row["count"]),
                         "missing_fraction_in_span": float(1 - row["count"] / expected)})
    per_year = {}
    for y, g in city.groupby(city["date"].dt.year):
        per_year[int(y)] = {"calendar_days": int(len(g)), "valid_days": int(g["valid_day"].sum())}
    return {
        "data_origin": REAL_ORIGIN,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {"name": "India Air Quality Database, XKDR Forum", "url": BASE,
                   "network": "CPCB CAAQM (source=cpcb_caaqm); US Embassy monitors excluded",
                   "city": "Delhi (API exact match on city name; NCR towns outside Delhi are not included)",
                   "licence": "CC BY 4.0",
                   "citation": "Patnaik, A. (2026). India Air Quality Database. XKDR Forum. "
                               "https://doi.org/10.5281/zenodo.24869180",
                   "credit": "Central Pollution Control Board (CPCB), CAAQM network",
                   "caveat": "Published as received: no gap filling, outlier removal or calibration "
                             "by XKDR; CPCB labels readings preliminary / not fully validated."},
        "timestamps": "CPCB timestamps are naive Indian Standard Time (IST), on the hour (per XKDR docs); "
                      "daily values are IST calendar days.",
        "units": "PM2.5 in ug/m3",
        "aggregation": {"station_day": f"mean of hourly values; requires >= {min_hours} valid hours else NaN",
                        "city_day": f"unweighted mean of valid station-days; requires >= {min_stations} "
                                    "stations else NaN",
                        "min_hours": min_hours, "min_stations": min_stations},
        "cleaning": report, "schema_notes": notes,
        "stations": {"n_stations": len(stations), "detail": stations},
        "coverage": {
            "requested_range": [start, end], "n_calendar_days": int(len(city)),
            "n_valid_days": int(len(valid)), "n_missing_days": int(len(city) - len(valid)),
            "missing_day_fraction": float(1 - len(valid) / len(city)),
            "stations_per_valid_day": {"min": int(valid["n_stations"].min()) if len(valid) else 0,
                                       "median": float(valid["n_stations"].median()) if len(valid) else 0,
                                       "max": int(valid["n_stations"].max()) if len(valid) else 0},
            "threshold_sensitivity": sens, "valid_days_by_year": per_year},
        "diagnostics": {"stuck_run_share": _stuck_share(clean)},
        "raw_manifest_files": (manifest or {}).get("files", []),
        "limitations": [
            "Station set changes over time; the city mean can shift when stations join or leave.",
            "Unweighted station mean is not population- or area-weighted.",
            "Values are preliminary CPCB data, not independently validated."],
    }


def process(raw_dir, out_dir, start, end, min_stations=5, min_hours=16) -> dict:
    raw = load_raw_months(raw_dir)
    std, notes = normalize_pm25(raw)
    clean, report = clean_air_quality(std)
    city, stn = build_daily(clean, start, end, min_stations, min_hours)
    manifest_path = Path(raw_dir) / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    prov = make_provenance(clean, report, notes, city, stn, start, end, min_stations, min_hours, manifest)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    city.to_csv(out / "city_daily_pm25.csv", index=False)
    stn.to_csv(out / "station_daily_pm25.csv", index=False)
    (out / "aq_provenance.json").write_text(json.dumps(prov, indent=1, default=str), encoding="utf-8")
    return prov
