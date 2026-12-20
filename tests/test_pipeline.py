import builtins
import json

from src.pipeline import run_analysis


def test_end_to_end(synthetic, tmp_path):
    out = tmp_path / "res"
    s = run_analysis(synthetic / "aq.csv", synthetic / "met.csv", out, synthetic / "fires.csv")
    assert s["has_pblh"] and s["has_fires"]
    for name in ["summary", "seasonal", "correlations", "conditional", "episodes", "model", "timeseries"]:
        json.loads((out / f"{name}.json").read_text())
    model = json.loads((out / "model.json").read_text())
    if model["status"] == "available":
        assert "random_forest" in model["feature_sets"]["meteo_no_pblh_plus_fires"]["models"]
    else:
        assert model["status"] == "unavailable"
        assert "Scikit-learn could not be loaded" in model["message"]
    seasonal = {r["season"]: r["mean"] for r in json.loads((out / "seasonal.json").read_text())}
    assert seasonal["winter"] > seasonal["monsoon"]


def test_non_ml_pipeline_runs_when_sklearn_cannot_load(synthetic, tmp_path, monkeypatch):
    original_import = builtins.__import__

    def reject_sklearn(name, *args, **kwargs):
        if name == "sklearn" or name.startswith("sklearn."):
            raise ImportError("blocked by test")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_sklearn)
    out = tmp_path / "without-ml"
    summary = run_analysis(synthetic / "aq.csv", synthetic / "met.csv", out, synthetic / "fires.csv")

    assert summary["n_days_with_pm25"] > 0
    seasonal = json.loads((out / "seasonal.json").read_text())
    correlations = json.loads((out / "correlations.json").read_text())
    conditional = json.loads((out / "conditional.json").read_text())
    episodes = json.loads((out / "episodes.json").read_text())
    timeseries = json.loads((out / "timeseries.json").read_text())
    model = json.loads((out / "model.json").read_text())

    assert {row["season"] for row in seasonal} == {
        "winter", "pre-monsoon", "monsoon", "post-monsoon"
    }
    assert correlations["all"] and conditional and episodes and timeseries
    assert model["status"] == "unavailable"
    assert "Scikit-learn could not be loaded" in model["message"]
    assert "blocked by test" in model["message"]
    assert {"meteo_no_pblh", "meteo_with_pblh", "meteo_no_pblh_plus_fires"} <= set(
        model["feature_sets"])
    for result in model["feature_sets"].values():
        if "error" not in result:
            assert {"persistence_baseline", "mean_baseline"} <= set(result["models"])
            assert "ridge" not in result["models"]
            assert "random_forest" not in result["models"]
