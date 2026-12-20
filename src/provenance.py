"""Provenance helpers: file hashes, real-data gate, and a generated audit report."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

REAL_ORIGIN = "xkdr_cpcb_caaqm_real"
NON_XKDR_ORIGIN = "user_supplied_non_xkdr"
REAL_NETWORK = "CPCB CAAQM (source=cpcb_caaqm); US Embassy monitors excluded"
REAL_SOURCE_URL = "https://airquality.xkdr.org"
NON_XKDR_NETWORK = "user-identified non-XKDR; not independently verified"


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _read_provenance(path: Path) -> dict:
    try:
        prov = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Cannot read AQ provenance at {path}: {exc}") from exc
    if not isinstance(prov, dict):
        raise SystemExit(f"AQ provenance at {path} must contain a JSON object.")
    return prov


def require_real_provenance(path) -> dict:
    """Refuse to analyse unless the daily AQ file was produced by `process-xkdr` from real downloads."""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"{p} not found. Run `fetch-xkdr` then `process-xkdr`, or identify another "
                         "input with `process-aq --source-name`.")
    prov = _read_provenance(p)
    if prov.get("data_origin") != REAL_ORIGIN:
        raise SystemExit(f"Provenance origin is {prov.get('data_origin')!r}, expected {REAL_ORIGIN!r}.")
    source = prov.get("source", {})
    if not isinstance(source, dict):
        raise SystemExit("XKDR provenance is missing its source details.")
    if source.get("network") != REAL_NETWORK or source.get("url") != REAL_SOURCE_URL:
        raise SystemExit("XKDR provenance is incomplete or does not identify the CPCB CAAQM-only source.")
    return prov


def require_analysis_provenance(path, allow_unverified: bool = False) -> dict:
    """Accept verified XKDR provenance or an explicitly identified non-XKDR source with opt-in."""
    p = Path(path)
    if not p.exists():
        raise SystemExit(f"{p} not found. Run `process-xkdr` or `process-aq --source-name ...` first.")
    prov = _read_provenance(p)

    origin = prov.get("data_origin")
    if origin == REAL_ORIGIN:
        return require_real_provenance(p)
    if origin != NON_XKDR_ORIGIN:
        raise SystemExit(f"Unrecognized AQ provenance origin {origin!r}; refusing analysis.")

    source = prov.get("source", {})
    if not isinstance(source, dict):
        raise SystemExit("Non-XKDR provenance must include source details.")
    digest = str(source.get("input_sha256", ""))
    if (prov.get("verification_status") != "unverified"
            or source.get("network") != NON_XKDR_NETWORK
            or not isinstance(source.get("name"), str)
            or not source["name"].strip()
            or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest.lower())):
        raise SystemExit("Non-XKDR provenance must include an identified source and input-file SHA-256.")
    if not allow_unverified:
        raise SystemExit("This input is identified as non-XKDR but is not independently verified. "
                         "Review its source and pass --allow-unverified to analyse it.")
    return prov


def make_non_xkdr_provenance(source_name, input_path, report, city, min_stations, min_hours,
                             daily_input, output_files) -> dict:
    """Describe user-identified input without asserting CPCB/XKDR verification."""
    name = str(source_name).strip()
    if not name:
        raise ValueError("A non-empty source name is required for non-XKDR input.")
    p = Path(input_path)
    valid = city.dropna(subset=["pm25"])
    dates = city["date"].dropna()
    return {
        "data_origin": NON_XKDR_ORIGIN,
        "verification_status": "unverified",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {"name": name, "network": NON_XKDR_NETWORK, "input_file": p.name,
                   "input_path": str(p.resolve()), "input_sha256": sha256_file(p)},
        "cleaning": report,
        "aggregation": {"daily_input": bool(daily_input), "min_hours": int(min_hours),
                        "min_stations": int(min_stations),
                        "missing_pm25_values_filled": False},
        "coverage": {"date_range": ([str(dates.min().date()), str(dates.max().date())]
                                    if len(dates) else []),
                     "n_days": int(len(city)), "n_valid_days": int(len(valid)),
                     "n_missing_days": int(len(city) - len(valid))},
        "output_sha256": {label: sha256_file(path) for label, path in output_files.items()},
        "limitations": [
            "The input source was identified by the user and was not independently verified.",
            "This dataset is not represented as CPCB/XKDR-verified data.",
            "Missing PM2.5 observations were not filled.",
        ],
    }


def write_audit_markdown(prov: dict, path) -> None:
    c, cl = prov["coverage"], prov["cleaning"]
    L = ["# Dataset audit — generated from real data (do not edit by hand)", "",
         f"Generated: {prov['generated_at_utc']}", "",
         "## Source", f"- {prov['source']['name']} ({prov['source']['url']})",
         f"- Network: {prov['source']['network']}; city filter: {prov['source']['city']}",
         f"- Licence: {prov['source']['licence']}", f"- Cite: {prov['source']['citation']}",
         f"- Credit sources: {prov['source']['credit']}", "",
         "## Method",
         f"- Timestamps: {prov['timestamps']}", f"- Units: {prov['units']}",
         f"- Station-day: {prov['aggregation']['station_day']}",
         f"- City-day: {prov['aggregation']['city_day']}",
         f"- Thresholds: min_hours={prov['aggregation']['min_hours']}, "
         f"min_stations={prov['aggregation']['min_stations']}", "",
         "## Coverage",
         f"- Requested range: {c['requested_range'][0]} to {c['requested_range'][1]} ({c['n_calendar_days']} days)",
         f"- Valid city-days: {c['n_valid_days']} | missing/invalid: {c['n_missing_days']} "
         f"({c['missing_day_fraction']:.1%})",
         f"- Stations (ever reporting): {prov['stations']['n_stations']}",
         f"- Stations per valid day: min {c['stations_per_valid_day']['min']}, "
         f"median {c['stations_per_valid_day']['median']}, max {c['stations_per_valid_day']['max']}",
         f"- Threshold sensitivity (valid days by min_stations): {c['threshold_sensitivity']}", "",
         "## Cleaning report",
         f"- Rows in/out: {cl['rows_in']} / {cl['rows_out']}",
         f"- Bad timestamps: {cl['bad_timestamps']}; duplicates dropped: {cl['duplicate_station_timestamps_dropped']}",
         f"- Negative values nulled: {cl['negative_values_nulled']}; implausible: {cl['implausible_values_nulled']}",
         f"- Missing fraction (null PM2.5 among rows): {cl['missing_fraction']}", "",
         "## Diagnostics (flagged, NOT removed)",
         f"- Share of observations inside constant runs of >=24 identical hourly values: "
         f"{prov['diagnostics']['stuck_run_share']:.2%}", "",
         "## Missing days by year", json.dumps(c["valid_days_by_year"]), ""]
    Path(path).write_text("\n".join(L), encoding="utf-8")
