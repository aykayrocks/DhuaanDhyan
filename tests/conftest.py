import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def synthetic(tmp_path):
    """Synthetic fixture for TESTING CODE ONLY. Never used by the dashboard."""
    rng = np.random.default_rng(1)
    days = pd.date_range("2022-01-01", "2023-12-31", freq="D")
    hours = pd.date_range("2021-12-31 18:30", "2024-01-01 00:00", freq="h")  # UTC
    met = pd.DataFrame({"time": hours})
    doy = met["time"].dt.dayofyear
    met["temperature_2m"] = 25 - 12 * np.cos(2 * np.pi * (doy - 15) / 365) + rng.normal(0, 1, len(met))
    met["relative_humidity_2m"] = rng.uniform(30, 90, len(met))
    met["wind_speed_10m"] = rng.uniform(0.5, 5, len(met))
    met["wind_direction_10m"] = rng.uniform(0, 360, len(met))
    met["surface_pressure"] = 990 + rng.normal(0, 2, len(met))
    met["precipitation"] = rng.exponential(0.05, len(met))
    met["boundary_layer_height"] = rng.uniform(100, 1500, len(met))
    met.to_csv(tmp_path / "met.csv", index=False)
    winter = days.month.isin([11, 12, 1, 2])
    pm = np.where(winter, 180, 60) + rng.normal(0, 25, len(days))
    pd.DataFrame({"date": days, "pm25": pm, "n_stations": 8}).to_csv(tmp_path / "aq.csv", index=False)
    fires = pd.DataFrame({
        "latitude": rng.uniform(29, 31, 3000), "longitude": rng.uniform(74, 77, 3000),
        "acq_date": rng.choice(days.strftime("%Y-%m-%d"), 3000), "confidence": rng.choice(["l", "n", "h"], 3000),
        "frp": rng.uniform(1, 50, 3000)})
    fires.to_csv(tmp_path / "fires.csv", index=False)
    return tmp_path


# ---- Guard: tests must never write into the real data/ or results/ folders. ----
from pathlib import Path  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]


def _snapshot():
    snap = {}
    for sub in ("data/raw", "data/processed", "results"):
        for p in (_ROOT / sub).rglob("*"):
            if p.is_file():
                st = p.stat()
                snap[str(p)] = (st.st_size, st.st_mtime_ns)
    return snap


@pytest.fixture(scope="session", autouse=True)
def _no_writes_to_real_dirs():
    before = _snapshot()
    yield
    assert _snapshot() == before, "A test modified data/raw, data/processed or results/"
