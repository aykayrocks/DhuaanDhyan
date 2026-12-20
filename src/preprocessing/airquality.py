"""Clean ground-level air-quality data and build a daily city series.

Assumption: timestamps in CPCB / data.gov.in files are local time (IST).
"""
import numpy as np
import pandas as pd

POLLUTANTS = ["pm25", "pm10", "no2", "so2", "co", "o3"]

# Generous physical upper bounds; values above are treated as sensor errors.
MAX_PLAUSIBLE = {"pm25": 1500, "pm10": 2500, "no2": 1000, "so2": 1000, "co": 100, "o3": 1000}

ALIASES = {
    "timestamp": ["timestamp", "datetime", "date_time", "from date", "from_date",
                  "sampling date", "date", "datetimelocal"],
    "station": ["station", "station name", "station_name", "stationname", "location", "site", "station id"],
    "pm25": ["pm25", "pm2.5", "pm2_5", "pm2.5 (ug/m3)", "pm2.5 (µg/m³)"],
    "pm10": ["pm10", "pm10 (ug/m3)", "pm10 (µg/m³)"],
    "no2": ["no2", "no2 (ug/m3)", "no2 (µg/m³)"],
    "so2": ["so2", "so2 (ug/m3)", "so2 (µg/m³)"],
    "co": ["co", "co (mg/m3)", "co (mg/m³)"],
    "o3": ["o3", "ozone", "o3 (ug/m3)", "o3 (µg/m³)"],
}


def standardize_columns(df: pd.DataFrame, overrides: dict | None = None) -> pd.DataFrame:
    """Rename source columns to the standard names. `overrides` maps standard -> source name."""
    lowered = {c.strip().lower(): c for c in df.columns}
    rename = {}
    for std, candidates in ALIASES.items():
        if overrides and std in overrides:
            rename[overrides[std]] = std
            continue
        for cand in candidates:
            if cand in lowered:
                rename[lowered[cand]] = std
                break
    out = df.rename(columns=rename)
    missing = [c for c in ("timestamp", "station") if c not in out.columns]
    if missing:
        raise ValueError(
            f"Could not find columns for {missing}. Found: {list(df.columns)}. "
            "Pass explicit names with --timestamp-col / --station-col."
        )
    return out


def clean_air_quality(df: pd.DataFrame, dayfirst: bool = False) -> tuple[pd.DataFrame, dict]:
    """Parse timestamps, coerce numerics, drop duplicates, null implausible values.

    Returns (clean_df, report). The report doubles as dataset-audit evidence.
    """
    report = {"rows_in": int(len(df))}
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"], errors="coerce", dayfirst=dayfirst)
    report["bad_timestamps"] = int(out["timestamp"].isna().sum())
    out = out.dropna(subset=["timestamp"])
    if getattr(out["timestamp"].dt, "tz", None) is not None:
        out["timestamp"] = out["timestamp"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)

    present = [p for p in POLLUTANTS if p in out.columns]
    for p in present:
        out[p] = pd.to_numeric(out[p], errors="coerce")
    n_dup = int(out.duplicated(subset=["station", "timestamp"]).sum())
    report["duplicate_station_timestamps_dropped"] = n_dup
    out = out.drop_duplicates(subset=["station", "timestamp"], keep="first")

    report["negative_values_nulled"] = {}
    report["implausible_values_nulled"] = {}
    for p in present:
        neg = out[p] < 0
        big = out[p] > MAX_PLAUSIBLE[p]
        report["negative_values_nulled"][p] = int(neg.sum())
        report["implausible_values_nulled"][p] = int(big.sum())
        out.loc[neg | big, p] = np.nan
    report["missing_fraction"] = {p: float(out[p].isna().mean()) for p in present}
    report["n_stations"] = int(out["station"].nunique())
    report["time_range"] = [str(out["timestamp"].min()), str(out["timestamp"].max())]
    report["rows_out"] = int(len(out))
    return out.sort_values(["station", "timestamp"]).reset_index(drop=True), report


def station_daily(df: pd.DataFrame, pollutant: str = "pm25", hourly: bool = True,
                  min_hours: int = 16) -> pd.DataFrame:
    """Daily mean per station. For hourly data a day needs >= min_hours valid hours
    (a common 16/24 completeness rule) or it is set to NaN."""
    d = df[["station", "timestamp", pollutant]].dropna(subset=[pollutant]).copy()
    d["date"] = d["timestamp"].dt.floor("D")
    g = d.groupby(["station", "date"])[pollutant].agg(["mean", "count"]).reset_index()
    if hourly:
        g.loc[g["count"] < min_hours, "mean"] = np.nan
    return g.rename(columns={"mean": pollutant, "count": "n_obs"})


def city_daily(stn: pd.DataFrame, pollutant: str = "pm25", min_stations: int = 3) -> pd.DataFrame:
    """City-wide daily mean across stations; NaN if fewer than min_stations reported."""
    v = stn.dropna(subset=[pollutant])
    g = v.groupby("date")[pollutant].agg(["mean", "count"]).reset_index()
    g.loc[g["count"] < min_stations, "mean"] = np.nan
    return g.rename(columns={"mean": pollutant, "count": "n_stations"})
