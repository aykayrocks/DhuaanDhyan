import numpy as np
import pandas as pd

from src.analysis.episodes import find_episodes
from src.attribution.fires import angular_diff, bearing_deg, haversine_km


def test_episodes_break_on_missing_days():
    idx = pd.date_range("2023-01-01", periods=8)
    s = pd.Series([200, 200, np.nan, 200, 200, 200, 50, 200], index=idx)
    ep = find_episodes(s, 120, min_days=3)
    assert len(ep) == 1 and ep.loc[0, "duration_days"] == 3


def test_geometry():
    assert abs(haversine_km(28.6, 77.2, 29.6, 77.2) - 111.2) < 1
    assert abs(bearing_deg(28.6, 77.2, 29.6, 77.2) - 0) < 1      # north
    assert abs(bearing_deg(28.6, 77.2, 28.6, 78.2) - 90) < 1     # east
    assert angular_diff(350, 10) == 20
