"""Upload results/*.json to S3. Credentials come from your AWS profile/environment
(aws configure), never from this file.   Usage: python scripts/upload_results.py <bucket>"""
import sys
from pathlib import Path

import boto3

bucket = sys.argv[1]
s3 = boto3.client("s3")
for f in sorted((Path(__file__).resolve().parents[1] / "results").glob("*.json")):
    s3.upload_file(str(f), bucket, f"results/{f.name}")
    print("uploaded", f.name)
