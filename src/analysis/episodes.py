"""Pollution-episode detection."""
import pandas as pd


def find_episodes(series: pd.Series, threshold: float, min_days: int = 3) -> pd.DataFrame:
    """Find runs of consecutive days with value > threshold.

    `series` is indexed by date. Missing days break a run (we never assume exceedance
    on days with no data).
    """
    s = series.sort_index()
    s = s.reindex(pd.date_range(s.index.min(), s.index.max(), freq="D"))
    above = (s > threshold).fillna(False)
    run_id = (above != above.shift()).cumsum()
    rows = []
    for _, grp in s[above].groupby(run_id[above]):
        if len(grp) >= min_days:
            rows.append({"start": grp.index[0], "end": grp.index[-1], "duration_days": len(grp),
                         "peak": float(grp.max()), "peak_date": grp.idxmax(), "mean": float(grp.mean())})
    cols = ["start", "end", "duration_days", "peak", "peak_date", "mean"]
    return pd.DataFrame(rows, columns=cols)
