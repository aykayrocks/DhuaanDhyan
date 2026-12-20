"""Meteorological preprocessing: UTC hourly ERA5-based data -> IST daily features."""
from pathlib import Path

import numpy as np
import pandas as pd

IST_OFFSET = pd.Timedelta(hours=5, minutes=30)
MIN_PBLH_HOURS = 20  # valid hourly PBLH values required for a daily PBLH/ventilation value


PBLH = "boundary_layer_height"


def load_meteo_hourly(path, pblh_fill_path=None) -> pd.DataFrame:
    """Load the Open-Meteo hourly file. If `pblh_fill_path` (CDS ERA5 PBLH CSV) is given and exists,
    fill ONLY the hours where Open-Meteo's PBLH is null; see fill_pblh."""
    df = pd.read_csv(path)
    df["time"] = pd.to_datetime(df["time"])  # requested as GMT/UTC at download
    if pblh_fill_path is not None and Path(pblh_fill_path).exists():
        cds = pd.read_csv(pblh_fill_path)
        cds["time"] = pd.to_datetime(cds["time"])
        df, report = fill_pblh(df, cds)
        df.attrs["pblh_fill"] = report
    return df


def _pearson(a: pd.Series, b: pd.Series):
    if len(a) < 3 or a.std() == 0 or b.std() == 0:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def fill_pblh(hourly: pd.DataFrame, cds: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Fill null Open-Meteo PBLH hours with ERA5 PBLH from CDS for the SAME UTC hour.

    Nothing is interpolated: an hour missing from both sources stays NaN. Hours that both sources
    have are left as Open-Meteo values and used to compare the two (they should agree closely, since
    both are ERA5). Adds `pblh_source` = openmeteo_era5 | cds_era5 | missing.
    """
    h = hourly.copy()
    if PBLH not in h.columns:
        h[PBLH] = np.nan
    c = cds[["time", PBLH]].dropna().drop_duplicates("time").set_index("time")[PBLH]
    from_cds = h["time"].map(c)
    was_missing = h[PBLH].isna()
    fill = was_missing & from_cds.notna()
    h["pblh_source"] = np.where(h[PBLH].notna(), "openmeteo_era5", "missing")
    h.loc[fill, PBLH] = from_cds[fill]
    h.loc[fill, "pblh_source"] = "cds_era5"

    both = (~was_missing) & from_cds.notna()
    diff = (hourly.loc[both, PBLH] - from_cds[both]) if both.any() else pd.Series(dtype=float)
    report = {
        "hours_missing_before": int(was_missing.sum()),
        "hours_filled_from_cds": int(fill.sum()),
        "hours_still_missing": int(h[PBLH].isna().sum()),
        "filled_range_utc": ([str(h.loc[fill, "time"].min()), str(h.loc[fill, "time"].max())]
                             if fill.any() else None),
        "overlap_check": {
            "n_hours_both_sources": int(both.sum()),
            "mean_diff_m": float(diff.mean()) if len(diff) else None,
            "mean_abs_diff_m": float(diff.abs().mean()) if len(diff) else None,
            "median_abs_diff_m": float(diff.abs().median()) if len(diff) else None,
            "pearson_r": _pearson(hourly.loc[both, PBLH], from_cds[both]),
            "note": "Open-Meteo minus CDS on hours both provide. Large differences mean the two are not "
                    "the same grid point/product and the fill should not be used as-is.",
        },
    }
    return h, report


def daily_meteo_ist(hourly: pd.DataFrame) -> pd.DataFrame:
    """Convert UTC timestamps to IST, then aggregate by IST calendar day so that
    meteorology lines up with IST-stamped monitor data."""
    h = hourly.copy()
    h["time_ist"] = h["time"] + IST_OFFSET
    h["date"] = h["time_ist"].dt.floor("D")

    speed = h["wind_speed_10m"]
    wd = np.deg2rad(h["wind_direction_10m"])
    h["_u"] = -speed * np.sin(wd)  # eastward component
    h["_v"] = -speed * np.cos(wd)  # northward component
    has_pblh = "boundary_layer_height" in h.columns
    if has_pblh:
        # Ventilation coefficient (m2/s) = mixing height x wind speed. Hourly, then averaged.
        h["ventilation"] = h["boundary_layer_height"] * speed

    agg = {
        "temp_mean": ("temperature_2m", "mean"),
        "temp_min": ("temperature_2m", "min"),
        "rh_mean": ("relative_humidity_2m", "mean"),
        "wind_speed_mean": ("wind_speed_10m", "mean"),
        "pressure_mean": ("surface_pressure", "mean"),
        "precip_sum": ("precipitation", "sum"),
        "_u": ("_u", "mean"),
        "_v": ("_v", "mean"),
        "n_hours": ("time", "count"),
    }
    if has_pblh:
        agg["pblh_mean"] = ("boundary_layer_height", "mean")
        agg["pblh_max"] = ("boundary_layer_height", "max")
        agg["ventilation"] = ("ventilation", "mean")
        agg["pblh_n_hours"] = ("boundary_layer_height", "count")
    if "pblh_source" in h.columns:
        h["_pblh_cds"] = (h["pblh_source"] == "cds_era5").astype(int)
        agg["pblh_hours_from_cds"] = ("_pblh_cds", "sum")
    d = h.groupby("date").agg(**agg).reset_index()
    if has_pblh:
        # A daily PBLH/ventilation value needs (nearly) a full day of valid hours. Days with
        # missing hours are set to NaN, never imputed or averaged over a partial day.
        incomplete = d["pblh_n_hours"] < MIN_PBLH_HOURS
        d.loc[incomplete, ["pblh_mean", "pblh_max", "ventilation"]] = np.nan
    d["wind_dir_mean"] = (np.degrees(np.arctan2(-d["_u"], -d["_v"])) + 360) % 360
    d = d.drop(columns=["_u", "_v"])
    return d[d["n_hours"] >= 20].reset_index(drop=True)  # drop partial days (edges)
