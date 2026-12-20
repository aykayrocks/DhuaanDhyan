"""Command-line entry point. Run from the project root:  python -m src.cli <command> --help"""
import argparse
import os

import pandas as pd

from src.config import (CDS_PBLH_CSV, CDS_PBLH_RAW, DATA_PROCESSED, DATA_RAW, DELHI_LAT, DELHI_LON,
                        FIRE_BBOX, RESULTS, ROOT)

ROOT_RESEARCH = ROOT / "research"


def cmd_fetch_meteo(a):
    import json
    from src.ingestion.meteo_openmeteo import fetch_hourly
    df = fetch_hourly(DELHI_LAT, DELHI_LON, a.start, a.end, models=a.models)
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    out = DATA_RAW / ("meteo_hourly.csv" if not a.out_name else a.out_name)
    if out.exists() and not a.overwrite:
        raise SystemExit(f"{out} exists. Raw files are not overwritten; use --out-name or --overwrite.")
    df.to_csv(out, index=False)
    out.with_suffix(".meta.json").write_text(json.dumps(df.attrs.get("response_meta", {}), indent=1))
    print(f"Saved {len(df)} hourly rows -> {out}")


def cmd_diagnose_pblh(a):
    import json
    from src.ingestion.diagnose_pblh import run
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    rep = run(DATA_RAW / "meteo_hourly.csv", DELHI_LAT, DELHI_LON, a.probe,
              DATA_PROCESSED / "pblh_diagnosis.json", cds_csv=CDS_PBLH_CSV)
    print(json.dumps(rep, indent=1))


def cmd_fetch_pblh_cds(a):
    import json
    from src.ingestion.pblh_cds import CdsNotConfigured, build_point_csv, download_pblh
    from src.preprocessing.meteo import fill_pblh, load_meteo_hourly
    try:
        download_pblh(a.start, a.end, DELHI_LAT, DELHI_LON, CDS_PBLH_RAW, force=a.force)
    except CdsNotConfigured as err:
        raise SystemExit(str(err))
    cds = build_point_csv(CDS_PBLH_RAW, DELHI_LAT, DELHI_LON, CDS_PBLH_CSV)
    print(f"Saved {len(cds)} hourly PBLH values (grid point {cds['grid_lat'].iloc[0]} N, "
          f"{cds['grid_lon'].iloc[0]} E) -> {CDS_PBLH_CSV}")
    meteo = DATA_RAW / "meteo_hourly.csv"
    if meteo.exists():
        _, report = fill_pblh(load_meteo_hourly(meteo), cds)
        print(json.dumps(report, indent=1))


def cmd_import_pblh_cds(a):
    import json
    from src.ingestion.pblh_cds import build_point_csv, import_file
    from src.preprocessing.meteo import fill_pblh, load_meteo_hourly
    for f in a.files:
        rec = import_file(f, DELHI_LAT, DELHI_LON, CDS_PBLH_RAW, force=a.force)
        print(f"Imported {f}: {rec['time_range_utc'][0]} .. {rec['time_range_utc'][1]} UTC, "
              f"grid point {rec['grid_point']}")
    cds = build_point_csv(CDS_PBLH_RAW, DELHI_LAT, DELHI_LON, CDS_PBLH_CSV)
    print(f"{CDS_PBLH_CSV} now holds {len(cds)} hourly values")
    meteo = DATA_RAW / "meteo_hourly.csv"
    if meteo.exists():
        _, report = fill_pblh(load_meteo_hourly(meteo), cds)
        print(json.dumps(report, indent=1))


def cmd_fetch_xkdr(a):
    from src.ingestion.xkdr import ApiKeyMissing, download_pm25
    try:
        m = download_pm25(a.start, a.end, DATA_RAW / "xkdr", city=a.city, force=a.force)
    except ApiKeyMissing as err:
        raise SystemExit(str(err))
    print(f"Done. {len(m['files'])} files recorded in data\\raw\\xkdr\\manifest.json")


def cmd_process_xkdr(a):
    import json
    from src.preprocessing.xkdr import process
    from src.provenance import write_audit_markdown
    prov = process(DATA_RAW / "xkdr", DATA_PROCESSED, a.start, a.end, a.min_stations, a.min_hours)
    write_audit_markdown(prov, ROOT_RESEARCH / "dataset_audit_generated.md")
    c = prov["coverage"]
    print(json.dumps({k: c[k] for k in ("n_calendar_days", "n_valid_days", "n_missing_days",
                                        "threshold_sensitivity", "valid_days_by_year")}, indent=1))
    print(f"Stations: {prov['stations']['n_stations']}. Audit -> research/dataset_audit_generated.md")


def cmd_fetch_firms(a):
    from src.ingestion.firms import fetch_firms
    key = os.environ.get("FIRMS_MAP_KEY")
    if not key:
        raise SystemExit("Set FIRMS_MAP_KEY first (PowerShell: $env:FIRMS_MAP_KEY='yourkey').")
    df = fetch_firms(key, FIRE_BBOX, a.start, a.end, a.source)
    out = DATA_RAW / "fires.csv"
    df.to_csv(out, index=False)
    print(f"Saved {len(df)} fire detections -> {out}")


def cmd_process_aq(a):
    from src.preprocessing.airquality import city_daily, clean_air_quality, standardize_columns, station_daily
    import json
    from src.provenance import make_non_xkdr_provenance
    raw = pd.read_csv(a.input, low_memory=False)
    overrides = {k: v for k, v in (("timestamp", a.timestamp_col), ("station", a.station_col),
                                   ("pm25", a.pm25_col)) if v}
    df, report = clean_air_quality(standardize_columns(raw, overrides), dayfirst=a.dayfirst)
    stn = station_daily(df, "pm25", hourly=not a.daily_input)
    city = city_daily(stn, "pm25", min_stations=a.min_stations)
    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    city_path = DATA_PROCESSED / "city_daily_pm25.csv"
    station_path = DATA_PROCESSED / "station_daily_pm25.csv"
    city.to_csv(city_path, index=False)
    stn.to_csv(station_path, index=False)
    (DATA_PROCESSED / "audit_report.json").write_text(json.dumps(report, indent=1))
    provenance = make_non_xkdr_provenance(
        a.source_name, a.input, report, city, a.min_stations, 16, a.daily_input,
        {"city_daily_pm25.csv": city_path, "station_daily_pm25.csv": station_path})
    (DATA_PROCESSED / "aq_provenance.json").write_text(
        json.dumps(provenance, indent=1, default=str), encoding="utf-8")
    print(json.dumps(report, indent=1))
    print(f"City-days with valid PM2.5: {city['pm25'].notna().sum()} of {len(city)}")


def cmd_analyze(a):
    from src.pipeline import run_analysis
    from src.provenance import NON_XKDR_ORIGIN, require_analysis_provenance
    provenance = require_analysis_provenance(DATA_PROCESSED / "aq_provenance.json",
                                             allow_unverified=a.allow_unverified)
    if provenance["data_origin"] == NON_XKDR_ORIGIN:
        print("WARNING: using explicitly identified non-XKDR data; source provenance is unverified.")
    fires = DATA_RAW / "fires.csv"
    use_cds = CDS_PBLH_CSV.exists() and not a.no_cds_pblh
    if use_cds:
        print(f"Filling Open-Meteo PBLH gaps from {CDS_PBLH_CSV} (see summary.json -> pblh_fill).")
    s = run_analysis(DATA_PROCESSED / "city_daily_pm25.csv", DATA_RAW / "meteo_hourly.csv",
                     RESULTS, fires if fires.exists() else None,
                     pblh_fill_csv=CDS_PBLH_CSV if use_cds else None)
    print(f"Analysis complete: {s['n_days_with_pm25']} days, {s['date_range']}. Results in {RESULTS}")


def main():
    p = argparse.ArgumentParser(prog="dhuaandhyan")
    sub = p.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("fetch-meteo"); m.add_argument("--start", required=True); m.add_argument("--end", required=True)
    m.add_argument("--models", default=None, help="e.g. era5 (default: Open-Meteo best match)")
    m.add_argument("--out-name", default=None); m.add_argument("--overwrite", action="store_true")
    m.set_defaults(f=cmd_fetch_meteo)
    d = sub.add_parser("diagnose-pblh"); d.add_argument("--probe", action="store_true")
    d.set_defaults(f=cmd_diagnose_pblh)
    c = sub.add_parser("fetch-pblh-cds", help="ERA5 PBLH from Copernicus CDS (fills Open-Meteo gaps)")
    c.add_argument("--start", required=True); c.add_argument("--end", required=True)
    c.add_argument("--force", action="store_true"); c.set_defaults(f=cmd_fetch_pblh_cds)
    ci = sub.add_parser("import-pblh-cds", help="add ERA5 PBLH .nc files downloaded from the CDS website")
    ci.add_argument("files", nargs="+"); ci.add_argument("--force", action="store_true")
    ci.set_defaults(f=cmd_import_pblh_cds)
    x = sub.add_parser("fetch-xkdr"); x.add_argument("--start", required=True); x.add_argument("--end", required=True)
    x.add_argument("--city", default="Delhi"); x.add_argument("--force", action="store_true")
    x.set_defaults(f=cmd_fetch_xkdr)
    px = sub.add_parser("process-xkdr"); px.add_argument("--start", required=True); px.add_argument("--end", required=True)
    px.add_argument("--min-stations", type=int, default=5); px.add_argument("--min-hours", type=int, default=16)
    px.set_defaults(f=cmd_process_xkdr)
    f = sub.add_parser("fetch-firms"); f.add_argument("--start", required=True); f.add_argument("--end", required=True)
    f.add_argument("--source", default="VIIRS_SNPP_SP"); f.set_defaults(f=cmd_fetch_firms)
    q = sub.add_parser("process-aq"); q.add_argument("--input", required=True)
    q.add_argument("--timestamp-col"); q.add_argument("--station-col"); q.add_argument("--pm25-col")
    q.add_argument("--dayfirst", action="store_true"); q.add_argument("--daily-input", action="store_true")
    q.add_argument("--min-stations", type=int, default=3)
    q.add_argument("--source-name", required=True,
                   help="user-identified source label; process-aq output remains unverified")
    q.set_defaults(f=cmd_process_aq)
    an = sub.add_parser("analyze"); an.add_argument("--allow-unverified", action="store_true")
    an.add_argument("--no-cds-pblh", action="store_true", help="ignore data/raw/pblh_era5_cds.csv")
    an.set_defaults(f=cmd_analyze)
    a = p.parse_args(); a.f(a)


if __name__ == "__main__":
    main()
