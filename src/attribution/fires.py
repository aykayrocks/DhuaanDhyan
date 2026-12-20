"""Satellite-fire indicators relative to Delhi.

IMPORTANT: these are POTENTIAL SOURCE INDICATORS, not source apportionment. Using the
daily mean wind at one point (Delhi) to define an 'upwind' sector is a crude proxy for
transport. Real trajectories (HYSPLIT) or a CTM are needed for defensible attribution.
"""
import numpy as np
import pandas as pd

from src.config import DELHI_LAT, DELHI_LON

EARTH_R_KM = 6371.0088


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi = p2 - p1
    dlmb = np.radians(np.asarray(lon2) - lon1)
    a = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlmb / 2) ** 2
    return 2 * EARTH_R_KM * np.arcsin(np.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    """Initial compass bearing from point 1 to point(s) 2, 0-360 (0 = north)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dlmb = np.radians(np.asarray(lon2) - lon1)
    x = np.sin(dlmb) * np.cos(p2)
    y = np.cos(p1) * np.sin(p2) - np.sin(p1) * np.cos(p2) * np.cos(dlmb)
    return (np.degrees(np.arctan2(x, y)) + 360) % 360


def filter_fires(fires: pd.DataFrame, min_confidence: str = "nominal") -> pd.DataFrame:
    """Quality filter. VIIRS confidence is l/n/h; MODIS is 0-100. Low-confidence VIIRS
    detections are dropped (they include many false alarms)."""
    f = fires.copy()
    conf = f["confidence"]
    if not pd.api.types.is_numeric_dtype(conf):
        keep = {"n", "nominal", "h", "high"} if min_confidence == "nominal" else {"h", "high"}
        f = f[conf.astype(str).str.lower().isin(keep)]
    else:
        f = f[conf >= (50 if min_confidence == "nominal" else 80)]
    return f


def angular_diff(a, b):
    return np.abs((np.asarray(a) - b + 180) % 360 - 180)


def daily_fire_features(fires: pd.DataFrame, met_daily: pd.DataFrame, radius_km: float = 600,
                        half_width_deg: float = 45, lookback_days: int = 3) -> pd.DataFrame:
    """For each date: fires in the last `lookback_days` within radius (regional) and the subset
    lying in the sector the day's mean wind blows FROM (upwind)."""
    f = fires.copy()
    f["date"] = pd.to_datetime(f["acq_date"]).dt.floor("D")
    f["dist"] = haversine_km(DELHI_LAT, DELHI_LON, f["latitude"].values, f["longitude"].values)
    f["brg"] = bearing_deg(DELHI_LAT, DELHI_LON, f["latitude"].values, f["longitude"].values)
    f = f[f["dist"] <= radius_km]
    frp = f["frp"] if "frp" in f.columns else pd.Series(1.0, index=f.index)
    f = f.assign(frp=frp.values)
    by_day = {d: g[["brg", "frp"]].to_numpy() for d, g in f.groupby("date")}

    rows = []
    for _, r in met_daily.iterrows():
        parts = [by_day[d] for d in pd.date_range(r["date"] - pd.Timedelta(days=lookback_days - 1), r["date"])
                 if d in by_day]
        arr = np.vstack(parts) if parts else np.empty((0, 2))
        up = angular_diff(arr[:, 0], r["wind_dir_mean"]) <= half_width_deg if len(arr) else np.array([], bool)
        rows.append({"date": r["date"], "fires_regional": int(len(arr)),
                     "fires_upwind": int(up.sum()), "frp_upwind_sum": float(arr[up, 1].sum()) if len(arr) else 0.0})
    return pd.DataFrame(rows)
