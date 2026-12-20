import numpy as np
import pandas as pd
import pytest

from src.preprocessing.airquality import city_daily, clean_air_quality, standardize_columns, station_daily
from src.preprocessing.meteo import daily_meteo_ist


def test_standardize_and_clean():
    raw = pd.DataFrame({"From Date": ["2023-01-01 00:00", "2023-01-01 00:00", "bad", "2023-01-01 01:00"],
                        "Station Name": ["A", "A", "A", "A"], "PM2.5": ["50", "50", "10", "-5"]})
    df, rep = clean_air_quality(standardize_columns(raw))
    assert rep["bad_timestamps"] == 1 and rep["duplicate_station_timestamps_dropped"] == 1
    assert rep["negative_values_nulled"]["pm25"] == 1
    assert df["pm25"].isna().sum() == 1


def test_missing_columns_raises():
    with pytest.raises(ValueError):
        standardize_columns(pd.DataFrame({"x": [1]}))


def test_completeness_rules():
    ts = pd.date_range("2023-01-01", periods=24, freq="h")
    rows = [{"station": s, "timestamp": t, "pm25": 100.0} for s in "ABC" for t in ts]
    rows += [{"station": "D", "timestamp": t, "pm25": 100.0} for t in ts[:5]]  # too few hours
    stn = station_daily(pd.DataFrame(rows))
    assert stn[stn.station == "D"]["pm25"].isna().all()
    assert city_daily(stn, min_stations=3)["pm25"].iloc[0] == 100.0
    assert np.isnan(city_daily(stn, min_stations=4)["pm25"].iloc[0])


def test_meteo_ist_alignment_and_wind_direction():
    t = pd.date_range("2023-01-01 18:30", periods=48, freq="h")  # = IST 2023-01-02 00:00 onward
    h = pd.DataFrame({"time": t, "temperature_2m": 10.0, "relative_humidity_2m": 50.0,
                      "wind_speed_10m": 2.0, "wind_direction_10m": 90.0, "surface_pressure": 1000.0,
                      "precipitation": 0.0})
    d = daily_meteo_ist(h)
    assert str(d["date"].iloc[0].date()) == "2023-01-02"
    assert abs(d["wind_dir_mean"].iloc[0] - 90) < 1e-6
