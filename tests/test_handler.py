import json
import sys

sys.path.insert(0, "aws/functions/api")
import app  # noqa: E402

from src.pipeline import run_analysis  # noqa: E402


def test_handler(synthetic, tmp_path, monkeypatch):
    run_analysis(synthetic / "aq.csv", synthetic / "met.csv", tmp_path)
    monkeypatch.setenv("RESULTS_LOCAL_DIR", str(tmp_path))
    ok = app.lambda_handler({"rawPath": "/summary"}, None)
    assert ok["statusCode"] == 200 and "limitations" in json.loads(ok["body"])
    assert app.lambda_handler({"rawPath": "/nope"}, None)["statusCode"] == 404
    assert app.lambda_handler({"rawPath": "/health"}, None)["statusCode"] == 200
