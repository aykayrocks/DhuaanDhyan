"""Download ERA5 boundary-layer height (PBLH) for one point from the Copernicus Climate Data Store.

Why this exists: Open-Meteo's ERA5 archive returns boundary_layer_height as null for every hour of
2024-01-01..2024-06-30, at every location tested and for every `models=` choice (checked 2026-12-19;
see research/dataset_audit.md). The official ERA5 on CDS is the same reanalysis, so it is used to fill
ONLY the hours Open-Meteo leaves empty (see src/preprocessing/meteo.py::fill_pblh).

Dataset: reanalysis-era5-single-levels, variable boundary_layer_height (short name blh, metres),
hourly, 0.25 deg grid. Licence: Copernicus licence (cite "Hersbach et al. (2023), ERA5 hourly data on
single levels from 1940 to present, Copernicus C3S CDS, DOI 10.24381/cds.adbb2d47").

Auth: a free CDS account. Accept the ERA5 licence on the dataset page once, then put your
personal access token in %USERPROFILE%\\.cdsapirc (never in this repo):
    url: https://cds.climate.copernicus.eu/api
    key: <PERSONAL-ACCESS-TOKEN>

One request per calendar month (small, quick to queue). Raw downloads are kept byte-for-byte in
data/raw/cds_pblh/ with a manifest (hashes, request, no token) and are never overwritten unless --force.
"""
import io
import json
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.ingestion.xkdr import month_windows
from src.provenance import sha256_file

DATASET = "reanalysis-era5-single-levels"
VARIABLE = "boundary_layer_height"
SHORT_NAME = "blh"
CDS_HELP = ("CDS is not set up. 1) Register at https://cds.climate.copernicus.eu and accept the ERA5 "
            "licence on the 'ERA5 hourly data on single levels' page (Download tab). 2) Copy your personal "
            "access token from your CDS profile into %USERPROFILE%\\.cdsapirc as two lines:\n"
            "  url: https://cds.climate.copernicus.eu/api\n  key: <PERSONAL-ACCESS-TOKEN>\n"
            "3) python -m pip install -r requirements-cds.txt")


class CdsNotConfigured(RuntimeError):
    pass


def area_around(lat: float, lon: float, pad: float = 0.25) -> list:
    """CDS area [north, west, south, east] that contains the nearest 0.25 deg grid points."""
    return [round(lat + pad, 2), round(lon - pad, 2), round(lat - pad, 2), round(lon + pad, 2)]


def build_request(first_day: str, last_day: str, lat: float, lon: float) -> dict:
    days = pd.date_range(first_day, last_day, freq="D")
    if days.empty or days[0].to_period("M") != days[-1].to_period("M"):
        raise ValueError("A CDS request must cover days within one calendar month.")
    return {
        "product_type": ["reanalysis"],
        "variable": [VARIABLE],
        "year": [f"{days[0].year:04d}"],
        "month": [f"{days[0].month:02d}"],
        "day": [f"{d.day:02d}" for d in days],
        "time": [f"{h:02d}:00" for h in range(24)],
        "area": area_around(lat, lon),
        "data_format": "netcdf",
        "download_format": "unarchived",
    }


def _client():
    try:
        import cdsapi
    except ImportError as err:
        raise CdsNotConfigured(CDS_HELP) from err
    try:
        return cdsapi.Client(quiet=True, progress=False)
    except Exception as err:  # cdsapi raises a bare Exception when ~/.cdsapirc is missing/invalid
        raise CdsNotConfigured(f"{CDS_HELP}\n(cdsapi said: {err})") from err


def _netcdf_bytes(raw: bytes) -> bytes:
    """CDS sometimes returns a zip even when 'unarchived' is requested; take the single .nc inside."""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            nc = [n for n in z.namelist() if n.endswith(".nc")]
            if len(nc) != 1:
                raise ValueError(f"Expected one .nc file in the CDS zip, found {z.namelist()}")
            return z.read(nc[0])
    return raw


def _open(xr, path):
    """Open with whichever NetCDF engine is installed; say clearly what to install if none works."""
    errors = []
    for engine in ("netcdf4", "h5netcdf", None):
        try:
            return xr.open_dataset(path, engine=engine) if engine else xr.open_dataset(path)
        except Exception as err:  # noqa: BLE001 - try the next engine, report all at the end
            errors.append(f"{engine or 'default'}: {type(err).__name__}: {err}")
    raise RuntimeError("Could not open the CDS NetCDF file. Install a reader with "
                       "'python -m pip install -r requirements-cds.txt'. Details: " + " | ".join(errors))


def parse_point_netcdf(path, lat: float, lon: float) -> pd.DataFrame:
    """Nearest-grid-point hourly series -> DataFrame(time [UTC, naive], boundary_layer_height,
    grid_lat, grid_lon). Handles both the new CDS layout (valid_time) and the legacy one (time)."""
    import xarray as xr

    raw = Path(path).read_bytes()
    with tempfile.TemporaryDirectory() as tmp:
        nc_path = Path(tmp) / "blh.nc"
        nc_path.write_bytes(_netcdf_bytes(raw))
        with _open(xr, nc_path) as ds:
            name = SHORT_NAME if SHORT_NAME in ds.data_vars else VARIABLE
            if name not in ds.data_vars:
                raise ValueError(f"No {SHORT_NAME!r} variable in {path}; found {list(ds.data_vars)}")
            da = ds[name].sel(latitude=lat, longitude=lon, method="nearest")
            tdim = "valid_time" if "valid_time" in da.dims else "time"
            extra = [d for d in da.dims if d != tdim]  # e.g. expver in early-release files
            if extra:
                da = da.max(dim=extra, skipna=True)  # only one expver is non-null per hour
            df = pd.DataFrame({"time": pd.to_datetime(da[tdim].values),
                               VARIABLE: da.values.astype(float)})
            df["grid_lat"] = float(da["latitude"])
            df["grid_lon"] = float(da["longitude"])
    if getattr(df["time"].dt, "tz", None) is not None:
        df["time"] = df["time"].dt.tz_convert("UTC").dt.tz_localize(None)
    return df.sort_values("time").reset_index(drop=True)


def download_pblh(start: str, end: str, lat: float, lon: float, raw_dir, force: bool = False,
                  client=None) -> dict:
    """Download one NetCDF per month into raw_dir and record it in raw_dir/manifest.json."""
    client = client or _client()  # fail on missing setup before touching data/raw
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = raw_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {"files": {}}
    manifest.update({"dataset": DATASET, "variable": VARIABLE, "point": [lat, lon]})
    for first, last in month_windows(start, end):
        name = f"blh_{first}_{last}.nc"
        target = raw_dir / name
        rec = manifest["files"].get(name)
        if target.exists() and not force and rec and rec.get("sha256") == sha256_file(target):
            print(f"{name}: already downloaded, skipping.")
            continue
        req = build_request(first, last, lat, lon)
        print(f"{name}: requesting from CDS (this can queue for a few minutes)...")
        part = target.with_suffix(".part")
        client.retrieve(DATASET, req, str(part))
        try:
            parse_point_netcdf(part, lat, lon)  # refuse to keep a file we cannot read
        except Exception as err:
            raise RuntimeError(f"Downloaded {part} but could not read it: {err}\nThe download is kept; once "
                               f"fixed, run: python -m src.cli import-pblh-cds \"{part}\"") from err
        part.replace(target)
        manifest["files"][name] = {"request": req, "sha256": sha256_file(target),
                                   "bytes": target.stat().st_size,
                                   "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def import_file(nc_path, lat: float, lon: float, raw_dir, force: bool = False) -> dict:
    """Add a NetCDF downloaded by hand from the CDS website (same dataset/variable) to raw_dir.

    The file is checked, copied byte-for-byte under a name that states its time span, and recorded
    in the manifest with source "manual_web_download". The original file is left where it was.
    """
    df = parse_point_netcdf(nc_path, lat, lon)  # refuses files without blh
    first, last = df["time"].min(), df["time"].max()
    raw_dir = Path(raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    name = f"blh_{first:%Y-%m-%d}_{last:%Y-%m-%d}_web.nc"
    target = raw_dir / name
    if target.exists() and not force:
        raise FileExistsError(f"{target} exists; use --force to replace it.")
    target.write_bytes(Path(nc_path).read_bytes())
    manifest_path = raw_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text("utf-8")) if manifest_path.exists() else {"files": {}}
    manifest.update({"dataset": DATASET, "variable": VARIABLE, "point": [lat, lon]})
    manifest["files"][name] = {
        "source": "manual_web_download", "original_name": Path(nc_path).name,
        "time_range_utc": [str(first), str(last)], "hours": int(len(df)),
        "grid_point": [float(df["grid_lat"].iloc[0]), float(df["grid_lon"].iloc[0])],
        "sha256": sha256_file(target), "bytes": target.stat().st_size,
        "imported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest["files"][name]


def build_point_csv(raw_dir, lat: float, lon: float, out_csv) -> pd.DataFrame:
    """Combine all monthly NetCDFs listed in the manifest into one hourly CSV (time in UTC)."""
    raw_dir = Path(raw_dir)
    manifest = json.loads((raw_dir / "manifest.json").read_text("utf-8"))
    parts = [parse_point_netcdf(raw_dir / n, lat, lon) for n in sorted(manifest["files"])]
    if not parts:
        raise ValueError(f"No CDS files recorded in {raw_dir / 'manifest.json'}")
    df = pd.concat(parts).drop_duplicates("time").sort_values("time").reset_index(drop=True)
    out = df.copy()
    out["time"] = out["time"].dt.strftime("%Y-%m-%dT%H:%M")  # same format as the Open-Meteo file
    out.to_csv(out_csv, index=False)
    return df
