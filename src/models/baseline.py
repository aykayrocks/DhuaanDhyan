"""Baseline explanatory models with chronological validation.

These models measure how much PM2.5 variance meteorology (+ fire indicators) can ASSOCIATE
with, out of sample in time. They are not causal and not source apportionment.
"""
import numpy as np
import pandas as pd

METEO = ["temp_mean", "rh_mean", "wind_speed_mean", "pressure_mean", "precip_sum",
         "pblh_mean", "ventilation"]
FIRE = ["fires_regional", "fires_upwind", "frp_upwind_sum"]


def _load_ml_dependencies():
    """Load optional ML dependencies only when at least one feature set is usable."""
    try:
        from sklearn.ensemble import RandomForestRegressor
        from sklearn.inspection import permutation_importance
        from sklearn.linear_model import Ridge
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
    except Exception as exc:
        return None, (
            "Machine-learning models are unavailable because Scikit-learn could not be loaded "
            f"({type(exc).__name__}: {exc}). Install requirements-ml.txt where permitted."
        )
    return (RandomForestRegressor, permutation_importance, Ridge, make_pipeline, StandardScaler), None


def _metrics(y, pred):
    y = np.asarray(y, dtype=float)
    pred = np.asarray(pred, dtype=float)
    residual_sum = np.sum((y - pred) ** 2)
    total_sum = np.sum((y - np.mean(y)) ** 2)
    r2 = 1 - residual_sum / total_sum if total_sum else (1.0 if residual_sum == 0 else 0.0)
    return {"mae": float(np.mean(np.abs(y - pred))),
            "rmse": float(np.sqrt(np.mean((y - pred) ** 2))), "r2": float(r2)}


def evaluate(df: pd.DataFrame, target: str = "pm25", test_frac: float = 0.25, seed: int = 0) -> dict:
    d = df.sort_values("date").reset_index(drop=True)
    d["month_sin"] = np.sin(2 * np.pi * d["date"].dt.month / 12)
    d["month_cos"] = np.cos(2 * np.pi * d["date"].dt.month / 12)
    meteo = [c for c in METEO if c in d.columns]
    fire = [c for c in FIRE if c in d.columns]
    no_pblh = [c for c in meteo if c not in ("pblh_mean", "ventilation")]
    sets = {"meteo_no_pblh": no_pblh + ["month_sin", "month_cos"]}
    if len(no_pblh) < len(meteo):
        sets["meteo_with_pblh"] = meteo + ["month_sin", "month_cos"]
    if fire:
        sets["meteo_no_pblh_plus_fires"] = no_pblh + fire + ["month_sin", "month_cos"]

    out = {"target": target, "feature_sets": {}, "caveat":
           "Same-day association with chronological holdout; not causal; not source apportionment."}
    # Persistence = PM2.5 of the previous CALENDAR day (NaN if that day has no valid value).
    prev = d.set_index("date")[target]
    d["persistence"] = (d["date"] - pd.Timedelta(days=1)).map(prev).values
    eligible = {}
    for name, feats in sets.items():
        have_target = d.dropna(subset=[target])
        sub = d.dropna(subset=feats + [target, "persistence"]).reset_index(drop=True)
        acct = {"days_with_target": int(len(have_target)), "days_used": int(len(sub)),
                "days_excluded": int(len(have_target) - len(sub)),
                "excluded_because": "missing predictor (e.g. PBLH gap) or no valid previous-day PM2.5 "
                                    "for the persistence reference"}
        if len(sub) < 60:
            out["feature_sets"][name] = {"error": f"only {len(sub)} usable days (<60)", **acct}
            continue
        cut = int(len(sub) * (1 - test_frac))
        tr, te = sub.iloc[:cut], sub.iloc[cut:]
        eligible[name] = (feats, tr, te, acct)

    if not eligible:
        out["status"] = "insufficient_data"
        out["message"] = "No feature set had at least 60 usable days; models were not run."
        return out

    dependencies, error = _load_ml_dependencies()
    out["status"] = "unavailable" if error else "available"
    if error:
        out["message"] = error

    for name, (feats, tr, te, acct) in eligible.items():
        res = {**acct, "features": feats, "n_train": int(len(tr)), "n_test": int(len(te)),
               "train_period": [str(tr["date"].min().date()), str(tr["date"].max().date())],
               "test_period": [str(te["date"].min().date()), str(te["date"].max().date())],
               "models": {}}
        res["models"]["persistence_baseline"] = _metrics(te[target], te["persistence"])
        res["models"]["mean_baseline"] = _metrics(te[target], np.full(len(te), tr[target].mean()))
        if dependencies:
            (RandomForestRegressor, permutation_importance, Ridge,
             make_pipeline, StandardScaler) = dependencies
            ridge = make_pipeline(StandardScaler(), Ridge(alpha=1.0)).fit(tr[feats], tr[target])
            res["models"]["ridge"] = _metrics(te[target], ridge.predict(te[feats]))
            rf = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=seed, n_jobs=-1)
            rf.fit(tr[feats], tr[target])
            res["models"]["random_forest"] = _metrics(te[target], rf.predict(te[feats]))
            pi = permutation_importance(rf, te[feats], te[target], n_repeats=10, random_state=seed)
            res["rf_permutation_importance"] = sorted(
                [{"feature": f, "importance": float(m), "std": float(s)}
                 for f, m, s in zip(feats, pi.importances_mean, pi.importances_std)],
                key=lambda x: -x["importance"])
        out["feature_sets"][name] = res
    return out
