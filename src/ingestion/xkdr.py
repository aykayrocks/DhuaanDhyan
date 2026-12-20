"""Download Delhi CPCB CAAQM PM2.5 from the XKDR India Air Quality API.

Docs: https://airquality.xkdr.org/#docs   (data licence CC BY 4.0; cite in README/dashboard)
Auth: every request needs a free personal key (https://airquality.xkdr.org/signup) passed as a
bearer token. The key is read from the XKDR_API_KEY environment variable and is never stored in
files, URLs or manifests. The public demo key is NOT used: it is capped at 10,000 rows/query and can
only read 2024 bulk files, so it cannot cover 2022-2023.

Raw responses are saved byte-for-byte, one file per month, and never overwritten (use --force
to re-download). We request source=cpcb_caaqm only, so US Embassy readings are not mixed in.
"""
import csv
import io
import json
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests

from src.provenance import sha256_file

BASE = "https://airquality.xkdr.org"
SIGNUP_URL = BASE + "/signup"
KEY_ENV = "XKDR_API_KEY"
SOURCE_CPCB = "cpcb_caaqm"
RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


class ApiKeyMissing(RuntimeError):
    pass


def get_api_key() -> str:
    key = os.environ.get(KEY_ENV, "").strip()
    if not key:
        raise ApiKeyMissing(
            f"{KEY_ENV} is not set. Get a free key at {SIGNUP_URL} (name + email, pass the Cloudflare "
            "check, copy the key - it is shown once). Then in PowerShell (current window only):\n"
            f'  $env:{KEY_ENV} = "paste_your_key_here"')
    return key


def month_windows(start: str, end: str):
    """Yield (first_day, last_day) strings for each calendar month, clipped to [start, end]."""
    s, e = pd.Timestamp(start), pd.Timestamp(end)
    for first in pd.date_range(s.replace(day=1), e, freq="MS"):
        last = first + pd.offsets.MonthEnd(0)
        yield max(first, s).strftime("%Y-%m-%d"), min(last, e).strftime("%Y-%m-%d")


def _get(path: str, params: dict, key: str, retries: int = 3) -> requests.Response:
    if retries < 1:
        raise ValueError("retries must be at least 1")
    headers = {"Authorization": f"Bearer {key}"}
    for attempt in range(retries):
        try:
            r = requests.get(BASE + path, params=params, headers=headers, timeout=120)
        except requests.RequestException:
            if attempt == retries - 1:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code in RETRYABLE_STATUS and attempt < retries - 1:
            time.sleep(2 ** (attempt + 1))
            continue
        if r.status_code in (401, 403):
            raise PermissionError(f"API rejected the key (HTTP {r.status_code}). Check {KEY_ENV}.")
        r.raise_for_status()
        if r.status_code != 200:
            raise requests.HTTPError(f"Unexpected API status HTTP {r.status_code} for {path}.")
        return r
    raise RuntimeError("unreachable")


def _response_body(r: requests.Response) -> bytes:
    body = r.content
    if not body:
        raise RuntimeError("API returned an empty response body.")
    content_length = r.headers.get("Content-Length")
    content_encoding = str(r.headers.get("Content-Encoding", "identity")).lower()
    if content_length is not None and content_encoding in {"", "identity"}:
        try:
            expected = int(content_length)
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"API returned invalid Content-Length {content_length!r}.") from exc
        if expected != len(body):
            raise RuntimeError(
                f"Incomplete API response: Content-Length says {expected} bytes, received {len(body)}.")
    return body


def _validate_measurement_response(r: requests.Response, start: str, end: str) -> tuple[bytes, int]:
    header = r.headers.get("X-Truncated")
    if header is None:
        raise RuntimeError(f"{start[:7]}: response has no X-Truncated status; refusing to mark it complete.")
    truncated = str(header).strip().lower()
    if truncated in {"true", "1", "yes"}:
        raise RuntimeError(f"{start[:7]}: response truncated; refusing to save partial data.")
    if truncated not in {"", "false", "0", "no"}:
        raise RuntimeError(f"{start[:7]}: invalid X-Truncated header value {truncated!r}.")

    body = _response_body(r)
    try:
        reader = csv.reader(io.StringIO(body.decode("utf-8-sig"), newline=""))
        header = next(reader)
        names = [name.strip().lower() for name in header]
        required = (
            {"collected_at", "timestamp", "datetime"} & set(names)
            and {"station_id", "station"} & set(names)
            and {"parameter_name", "parameter"} & set(names)
            and "value" in names
        )
        if not required:
            raise RuntimeError(f"{start[:7]}: measurement CSV has an unrecognized header: {header!r}.")
        time_col = next(i for i, name in enumerate(names) if name in {"collected_at", "timestamp", "datetime"})
        row_count = 0
        for line_number, row in enumerate(reader, start=2):
            if not row or not any(value.strip() for value in row):
                continue
            if len(row) != len(header):
                raise RuntimeError(f"{start[:7]}: malformed or incomplete CSV row {line_number}.")
            try:
                row_date = pd.Timestamp(row[time_col]).date().isoformat()
            except (TypeError, ValueError) as exc:
                raise RuntimeError(f"{start[:7]}: invalid timestamp on CSV row {line_number}.") from exc
            if not start <= row_date <= end:
                raise RuntimeError(f"{start[:7]}: response contains out-of-range date {row_date}.")
            row_count += 1
    except (UnicodeDecodeError, csv.Error, StopIteration) as exc:
        raise RuntimeError(f"{start[:7]}: response is not a complete XKDR measurement CSV.") from exc

    reported_count = r.headers.get("X-Row-Count")
    if reported_count is None:
        raise RuntimeError(f"{start[:7]}: response has no X-Row-Count; refusing to mark it complete.")
    try:
        expected_count = int(reported_count)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"{start[:7]}: invalid X-Row-Count header {reported_count!r}.") from exc
    if expected_count != row_count:
        raise RuntimeError(
            f"{start[:7]}: incomplete response; header reports {expected_count} rows, "
            f"CSV contains {row_count}.")
    return body, row_count


def _write_bytes_atomic(path: Path, body: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.",
                                         suffix=".part", delete=False) as fh:
            temporary = Path(fh.name)
            fh.write(body)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


def _save_manifest(path: Path, manifest: dict) -> None:
    body = json.dumps(manifest, indent=1).encode("utf-8")
    _write_bytes_atomic(path, body)


def _entry(file: Path, r: requests.Response, params: dict, rows) -> dict:
    return {"file": file.name, "url": r.url, "params": params, "http_status": r.status_code,
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "bytes": file.stat().st_size, "sha256": sha256_file(file),
            "rows": rows, "x_row_count": r.headers.get("X-Row-Count"),
            "x_truncated": r.headers.get("X-Truncated")}


def download_pm25(start: str, end: str, out_dir, city: str = "Delhi", source: str = SOURCE_CPCB,
                  force: bool = False) -> dict:
    key = get_api_key()
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    manifest_path = out / "manifest.json"
    manifest = (json.loads(manifest_path.read_text()) if manifest_path.exists()
                else {"source": "XKDR India Air Quality API", "base_url": BASE, "files": []})
    manifest.update({"city": city, "source_filter": source, "parameter": "PM2.5", "agg": "raw",
                     "requested_start": start, "requested_end": end})

    def record(file, response, params, rows):
        manifest["files"] = [entry for entry in manifest["files"] if entry.get("file") != file.name]
        manifest["files"].append(_entry(file, response, params, rows))
        _save_manifest(manifest_path, manifest)

    # Source-side metadata, saved verbatim (what is published, schema, row cap, station list).
    for name, path, params, ext in (
            (f"meta_{stamp}", "/v1/meta", {}, "json"),
            (f"stations_{city.lower()}_{source}_{stamp}", "/v1/stations",
             {"city": city, "source": source, "format": "csv"}, "csv")):
        r = _get(path, params, key)
        f = out / f"{name}.{ext}"
        _write_bytes_atomic(f, _response_body(r))
        record(f, r, params, None)

    for first, last in month_windows(start, end):
        f = out / f"measurements_pm25_{city.lower()}_{source}_{first[:7]}.csv"
        if f.exists() and not force:
            entry = next((item for item in manifest["files"] if item.get("file") == f.name), None)
            if entry is None or entry.get("sha256") != sha256_file(f):
                raise RuntimeError(f"{f.name} exists but has no matching manifest hash; refusing to trust it.")
            print(f"skip (verified existing raw file is immutable): {f.name}")
            continue
        params = {"city": city, "parameter": "PM2.5", "source": source, "start": first, "end": last,
                  "agg": "raw", "format": "csv"}
        r = _get("/v1/measurements", params, key)
        body, rows = _validate_measurement_response(r, first, last)
        _write_bytes_atomic(f, body)
        record(f, r, params, rows)
        print(f"saved {f.name}: {rows} rows")
    return manifest
