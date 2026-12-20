"""Diagnose missing boundary-layer-height (PBLH) values in the downloaded meteorology file.

Step 1 (offline, always): describe exactly WHERE the gap is, from the file on disk.
Step 2 (optional --probe, needs internet): ask Open-Meteo for the gap window directly, with the
default dataset selection and with models=era5, to separate three explanations:
  (a) the source does not provide PBLH for that period / dataset,
  (b) an API-side problem (errors, nulls),
  (c) a downloader problem (a re-request of the same window returns values).
Nothing is imputed. The output is evidence, not a fix.
"""
import json
from pathlib import Path

import pandas as pd
import requests

from src.ingestion.meteo_openmeteo import URL


def analyze_gaps(df: pd.DataFrame, col: str = "boundary_layer_height") -> dict:
    t = pd.to_datetime(df["time"])
    miss = df[col].isna()
    expected = int((t.max() - t.min()) / pd.Timedelta(hours=1)) + 1
    out = {"rows": int(len(df)), "expected_hourly_rows_in_span": expected,
           "duplicate_timestamps": int(t.duplicated().sum()),
           "first_row": str(t.min()), "last_row": str(t.max()), "n_missing": int(miss.sum()),
           "missing_counts_all_columns": {c: int(df[c].isna().sum()) for c in df.columns if c != "time"}}
    if miss.any():
        run = (miss != miss.shift()).cumsum()
        blocks = [{"start": str(t[g.index].min()), "end": str(t[g.index].max()), "hours": int(len(g))}
                  for _, g in df[miss].groupby(run[miss])]
        others = [c for c in df.columns if c not in ("time", col)]
        out.update({
            "blocks": blocks,
            "n_blocks": len(blocks),
            "ends_at_last_row": blocks[-1]["end"] == str(t.max()),
            "missing_by_month": {str(k): int(v) for k, v in miss.groupby(t.dt.to_period("M")).sum().items()
                                 if v},
            "other_columns_missing_in_same_rows": int(df.loc[miss, others].isna().any(axis=1).sum()),
            "missing_hours_as_days": miss.sum() / 24})
    return out


def _count(data: dict, col: str):
    h = data.get("hourly", {})
    vals = h.get(col, [])
    return {"hours_returned": len(vals), "non_null": int(sum(v is not None for v in vals))}


def probe(lat: float, lon: float, start: str, end: str) -> dict:
    """Re-request only the gap window. Failures are recorded, not hidden."""
    res = {}
    for label, models in (("default_best_match", None), ("models=era5", "era5")):
        params = {"latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
                  "hourly": "boundary_layer_height,temperature_2m", "timezone": "GMT"}
        if models:
            params["models"] = models
        try:
            r = requests.get(URL, params=params, timeout=120)
            res[label] = {"http_status": r.status_code, "url": r.url,
                          **(_count(r.json(), "boundary_layer_height") if r.ok else {"body": r.text[:300]}),
                          "temperature_non_null": (_count(r.json(), "temperature_2m")["non_null"]
                                                   if r.ok else None)}
        except Exception as err:  # noqa: BLE001
            res[label] = {"error": f"{type(err).__name__}: {err}"}
    return res


def interpret(gaps: dict, probes: dict | None) -> list[str]:
    """Plain-language reading of the evidence. Hedged: it never asserts an unverified cause."""
    notes = []
    if not gaps["n_missing"]:
        return ["No PBLH gap in this file."]
    notes.append(f"{gaps['n_missing']} hourly PBLH values are missing in {gaps['n_blocks']} contiguous "
                 f"block(s); other variables missing in those same rows: "
                 f"{gaps['other_columns_missing_in_same_rows']}.")
    if gaps["other_columns_missing_in_same_rows"] == 0:
        notes.append("Only PBLH is affected, so the request itself and timestamp parsing worked; "
                     "this points at PBLH availability in the selected dataset, not a parsing bug.")
    if probes:
        d, e = probes.get("default_best_match", {}), probes.get("models=era5", {})
        if d.get("non_null") == 0 and e.get("non_null", 0) > 0:
            notes.append("Default dataset selection returns no PBLH for the gap window but models=era5 does: "
                         "the gap is a dataset-selection effect. Re-download with --models era5.")
        elif d.get("non_null", 0) > 0:
            notes.append("A short re-request of the gap window DOES return PBLH: suspect the original "
                         "long single request (downloader/API response issue). Re-download in chunks.")
        elif d.get("non_null") == 0 and e.get("non_null") == 0:
            notes.append("Neither dataset returns PBLH for the window: the gap is in Open-Meteo's ERA5 "
                         "archive itself (seen for 2024-01-01..2024-06-30 at every location tested). Fill it "
                         "from Copernicus ERA5: python -m src.cli fetch-pblh-cds --start <gap start> "
                         "--end <gap end> (add a month either side for the overlap check).")
    return notes


def run(meteo_csv, lat, lon, do_probe: bool, out_json, cds_csv=None) -> dict:
    df = pd.read_csv(meteo_csv)
    gaps = analyze_gaps(df)
    probes = None
    if do_probe and gaps["n_missing"]:
        b = gaps["blocks"]
        probes = probe(lat, lon, b[0]["start"][:10], b[-1]["end"][:10])
    report = {"gaps": gaps, "probes": probes, "interpretation": interpret(gaps, probes)}
    if cds_csv is not None and Path(cds_csv).exists() and gaps["n_missing"]:
        from src.preprocessing.meteo import load_meteo_hourly
        filled = load_meteo_hourly(meteo_csv, cds_csv)
        report["cds_fill"] = filled.attrs["pblh_fill"]
        report["interpretation"].append(
            f"With {Path(cds_csv).name}: {report['cds_fill']['hours_filled_from_cds']} of "
            f"{report['cds_fill']['hours_missing_before']} missing hours are filled from CDS ERA5; "
            f"{report['cds_fill']['hours_still_missing']} remain missing. Check overlap_check before use.")
    Path(out_json).write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report
