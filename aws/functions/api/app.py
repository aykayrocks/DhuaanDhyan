"""Lambda handler serving DhuaanDhyan analysis results (JSON files) behind API Gateway.

Results are read from S3 (RESULTS_BUCKET / RESULTS_PREFIX) or, for local testing,
from a folder (RESULTS_LOCAL_DIR). No credentials appear in code: Lambda uses its IAM role.
"""
import json
import os

ROUTES = {"summary", "seasonal", "correlations", "conditional", "episodes", "model", "timeseries"}
HEADERS = {"Content-Type": "application/json", "Access-Control-Allow-Origin": "*"}


def _respond(status, body):
    return {"statusCode": status, "headers": HEADERS, "body": json.dumps(body)}


def _load(name):
    local = os.environ.get("RESULTS_LOCAL_DIR")
    if local:
        with open(os.path.join(local, f"{name}.json"), encoding="utf-8") as fh:
            return json.load(fh)
    import boto3  # imported lazily so local tests need no AWS setup
    key = f"{os.environ.get('RESULTS_PREFIX', 'results/')}{name}.json"
    obj = boto3.client("s3").get_object(Bucket=os.environ["RESULTS_BUCKET"], Key=key)
    return json.loads(obj["Body"].read())


def lambda_handler(event, context):
    path = event.get("rawPath") or event.get("path") or "/"
    route = path.strip("/").split("/")[-1]
    if route in ("", "health"):
        return _respond(200, {"status": "ok", "routes": sorted(ROUTES)})
    if route not in ROUTES:
        return _respond(404, {"error": f"unknown route '{route}'", "routes": sorted(ROUTES)})
    try:
        return _respond(200, _load(route))
    except (FileNotFoundError, KeyError):
        return _respond(404, {"error": f"'{route}' not available; run the analysis and upload results."})
    except Exception as err:  # noqa: BLE001  (return a clean 500 instead of a stack trace)
        return _respond(500, {"error": type(err).__name__})
