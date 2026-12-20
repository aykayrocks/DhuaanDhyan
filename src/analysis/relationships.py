"""Correlation and conditional analyses. Everything here is ASSOCIATION, not causation."""
import numpy as np
import pandas as pd
from scipy import stats


def spearman_table(df: pd.DataFrame, target: str, features: list[str], min_n: int = 20) -> pd.DataFrame:
    rows = []
    for f in features:
        if f not in df.columns:
            continue
        pair = df[[target, f]].dropna()
        if len(pair) < min_n or pair[f].nunique() < 3:
            continue
        rho, p = stats.spearmanr(pair[f], pair[target])
        rows.append({"feature": f, "rho": float(rho), "p_value": float(p), "n": int(len(pair))})
    out = pd.DataFrame(rows, columns=["feature", "rho", "p_value", "n"])
    return out.reindex(out["rho"].abs().sort_values(ascending=False).index).reset_index(drop=True)


def seasonal_summary(df: pd.DataFrame, col: str, threshold: float) -> pd.DataFrame:
    g = df.dropna(subset=[col]).groupby("season")[col]
    out = g.agg(n_days="count", mean="mean", median="median",
                p90=lambda x: np.percentile(x, 90)).reset_index()
    out["share_days_above_threshold"] = [
        float((df.loc[df["season"] == s, col].dropna() > threshold).mean()) for s in out["season"]]
    return out


def conditional_bins(df: pd.DataFrame, bin_col: str, target: str, q: int = 3) -> pd.DataFrame:
    """Median target within tertiles of `bin_col`, computed separately for winter and
    non-winter days. Tests whether the SAME condition goes with different PM2.5 in different
    seasons. Bins are within-group, so season is not confounded with the bin edges."""
    rows = []
    for is_winter, grp in df.dropna(subset=[bin_col, target]).groupby("is_winter"):
        if len(grp) < q * 5 or grp[bin_col].nunique() < q:
            continue
        bins = pd.qcut(grp[bin_col], q, labels=False, duplicates="drop")
        for b, sub in grp.groupby(bins):
            rows.append({"group": "winter" if is_winter else "non-winter", "bin": int(b) + 1,
                         "bin_col": bin_col, "bin_low": float(sub[bin_col].min()),
                         "bin_high": float(sub[bin_col].max()),
                         f"median_{target}": float(sub[target].median()), "n": int(len(sub))})
    return pd.DataFrame(rows)
