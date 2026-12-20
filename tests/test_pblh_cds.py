"""Tests for filling Open-Meteo PBLH gaps with ERA5 PBLH from Copernicus CDS.

All frames and NetCDF files here are synthetic TEST FIXTURES built in tmp_path. They are not
observations and never leave tmp_path.
"""
import io
import json
import zipfile

import numpy as np
import pandas as pd
import pytest

from src.ingestion import pblh_cds
from src.ingestion.diagnose_pblh import analyze_gaps, interpret
from src.preprocessing.meteo import daily_meteo_ist, fill_pblh, load_meteo_hourly

LAT, LON = 28.6139, 77.2090


def _met(days=10, gap=("2024-01-04 00:00", "2024-01-06 23:00")):
    t = pd.date_range("2024-01-01 00:00", periods=24 * days, freq="h")
    m = pd.DataFrame({"time": t, "temperature_2m": 15.0, "relative_humidity_2m": 60.0,
                      "wind_speed_10m": 2.0, "wind_direction_10m": 270.0, "surface_pressure": 990.0,
                      "precipitation": 0.0, "boundary_layer_height": 500.0})
    m.loc[m["time"].between(*gap), "boundary_layer_height"] = np.nan
    return m


def _cds(start="2024-01-01 00:00", hours=24 * 10, value=510.0):
    return pd.DataFrame({"time": pd.date_range(start, periods=hours, freq="h"),
                         "boundary_layer_height": value})


# ---------- fill_pblh ----------
def test_fill_only_missing_hours_and_tag_source():
    m = _met()
    out, rep = fill_pblh(m, _cds())
    gap = m["boundary_layer_height"].isna()
    assert (out.loc[gap, "boundary_layer_height"] == 510).all()        # gap filled from CDS
    assert (out.loc[~gap, "boundary_layer_height"] == 500).all()       # Open-Meteo values untouched
    assert set(out.loc[gap, "pblh_source"]) == {"cds_era5"}
    assert set(out.loc[~gap, "pblh_source"]) == {"openmeteo_era5"}
    assert rep["hours_missing_before"] == 72 and rep["hours_filled_from_cds"] == 72
    assert rep["hours_still_missing"] == 0
    assert rep["overlap_check"]["n_hours_both_sources"] == 24 * 10 - 72
    assert rep["overlap_check"]["mean_diff_m"] == pytest.approx(-10.0)


def test_hours_missing_in_both_sources_stay_nan():
    m = _met()
    cds = _cds()
    cds = cds[cds["time"] < "2024-01-05 00:00"]                        # CDS covers only part of the gap
    out, rep = fill_pblh(m, cds)
    assert rep["hours_filled_from_cds"] == 24 and rep["hours_still_missing"] == 48
    assert set(out.loc[out["boundary_layer_height"].isna(), "pblh_source"]) == {"missing"}


def test_fill_matches_exact_hour_only():
    m = _met()
    out, rep = fill_pblh(m, _cds(start="2024-01-01 00:30"))           # off by 30 min: no match
    assert rep["hours_filled_from_cds"] == 0
    assert out["boundary_layer_height"].isna().sum() == 72


def test_daily_counts_cds_hours(tmp_path):
    m = _met()
    m.to_csv(tmp_path / "met.csv", index=False)
    _cds().to_csv(tmp_path / "cds.csv", index=False)
    h = load_meteo_hourly(tmp_path / "met.csv", tmp_path / "cds.csv")
    assert h.attrs["pblh_fill"]["hours_filled_from_cds"] == 72
    d = daily_meteo_ist(h)
    assert d["pblh_mean"].notna().all()
    assert d["pblh_hours_from_cds"].sum() == 72


def test_load_without_fill_file_is_unchanged(tmp_path):
    m = _met()
    m.to_csv(tmp_path / "met.csv", index=False)
    h = load_meteo_hourly(tmp_path / "met.csv", tmp_path / "does_not_exist.csv")
    assert "pblh_source" not in h.columns and h["boundary_layer_height"].isna().sum() == 72


# ---------- request building ----------
def test_request_is_one_month_hourly_point_box():
    r = pblh_cds.build_request("2024-02-01", "2024-02-29", LAT, LON)
    assert r["variable"] == ["boundary_layer_height"] and r["year"] == ["2024"] and r["month"] == ["02"]
    assert len(r["day"]) == 29 and len(r["time"]) == 24
    north, west, south, east = r["area"]
    assert south < LAT < north and west < LON < east
    with pytest.raises(ValueError):
        pblh_cds.build_request("2024-01-30", "2024-02-02", LAT, LON)


def test_missing_cdsapi_gives_setup_help(monkeypatch):
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *a, **k):
        if name == "cdsapi":
            raise ImportError("no cdsapi")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    with pytest.raises(pblh_cds.CdsNotConfigured, match=".cdsapirc"):
        pblh_cds._client()


# ---------- NetCDF parsing and download (needs xarray + netCDF4) ----------
def _write_nc(path, start, hours, value=600.0, tname="valid_time", expver=False):
    xr = pytest.importorskip("xarray")
    pytest.importorskip("netCDF4")
    t = pd.date_range(start, periods=hours, freq="h")
    lats, lons = np.array([28.75, 28.5]), np.array([77.0, 77.25])
    data = np.full((hours, 2, 2), value)
    data[:, 1, 1] = value + 1            # the nearest grid point to Delhi (28.5 N, 77.25 E)
    dims = (tname, "latitude", "longitude")
    if expver:
        data = np.stack([data, np.full_like(data, np.nan)], axis=1)
        dims = (tname, "expver", "latitude", "longitude")
    coords = {tname: t, "latitude": lats, "longitude": lons}
    if expver:
        coords["expver"] = ["0001", "0005"]
    xr.Dataset({"blh": (dims, data)}, coords=coords).to_netcdf(path)


@pytest.mark.parametrize("tname,expver", [("valid_time", False), ("time", False), ("valid_time", True)])
def test_parse_nearest_point(tmp_path, tname, expver):
    _write_nc(tmp_path / "x.nc", "2024-01-01", 48, tname=tname, expver=expver)
    df = pblh_cds.parse_point_netcdf(tmp_path / "x.nc", LAT, LON)
    assert len(df) == 48 and (df["boundary_layer_height"] == 601).all()
    assert df["grid_lat"].iloc[0] == 28.5 and df["grid_lon"].iloc[0] == 77.25
    assert df["time"].iloc[0] == pd.Timestamp("2024-01-01 00:00")


def test_parse_zipped_netcdf(tmp_path):
    _write_nc(tmp_path / "x.nc", "2024-01-01", 24)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.write(tmp_path / "x.nc", "data_stream-oper.nc")
    (tmp_path / "x.zip").write_bytes(buf.getvalue())
    assert len(pblh_cds.parse_point_netcdf(tmp_path / "x.zip", LAT, LON)) == 24


class _FakeClient:
    def __init__(self):
        self.calls = []

    def retrieve(self, dataset, request, target):
        self.calls.append((dataset, request))
        y, mth, days = request["year"][0], request["month"][0], request["day"]
        _write_nc(target, f"{y}-{mth}-{days[0]}", 24 * len(days))


def test_download_per_month_manifest_and_skip(tmp_path):
    pytest.importorskip("xarray")
    client = _FakeClient()
    m = pblh_cds.download_pblh("2024-01-30", "2024-02-02", LAT, LON, tmp_path / "raw", client=client)
    assert [c[1]["month"] for c in client.calls] == [["01"], ["02"]]
    assert set(m["files"]) == {"blh_2024-01-30_2024-01-31.nc", "blh_2024-02-01_2024-02-02.nc"}
    text = (tmp_path / "raw" / "manifest.json").read_text()
    assert "key" not in json.loads(text)                               # no token stored
    pblh_cds.download_pblh("2024-01-30", "2024-02-02", LAT, LON, tmp_path / "raw", client=client)
    assert len(client.calls) == 2                                      # existing months skipped
    df = pblh_cds.build_point_csv(tmp_path / "raw", LAT, LON, tmp_path / "cds.csv")
    assert len(df) == 24 * 4
    saved = pd.read_csv(tmp_path / "cds.csv")
    assert saved["time"].iloc[0] == "2024-01-30T00:00"


def test_unreadable_download_is_not_kept(tmp_path):
    pytest.importorskip("xarray")

    class Bad:
        def retrieve(self, dataset, request, target):
            open(target, "wb").write(b"not a netcdf")

    with pytest.raises(Exception):
        pblh_cds.download_pblh("2024-01-01", "2024-01-02", LAT, LON, tmp_path / "raw", client=Bad())
    assert not list((tmp_path / "raw").glob("*.nc"))


# ---------- diagnosis and pipeline ----------
def test_interpret_points_to_cds_when_no_dataset_has_pblh():
    g = analyze_gaps(_met())
    probes = {"default_best_match": {"non_null": 0}, "models=era5": {"non_null": 0}}
    assert any("fetch-pblh-cds" in n for n in interpret(g, probes))


def test_pipeline_reports_fill(synthetic, tmp_path):
    from src.pipeline import run_analysis
    met = pd.read_csv(synthetic / "met.csv")
    t = pd.to_datetime(met["time"])
    gap = t.between("2023-01-01", "2023-03-31 23:00")
    met.loc[gap, "boundary_layer_height"] = np.nan
    met.to_csv(synthetic / "met_gap.csv", index=False)
    cds = pd.DataFrame({"time": t.dt.strftime("%Y-%m-%dT%H:%M"),
                        "boundary_layer_height": met["boundary_layer_height"].fillna(700.0)})
    cds.to_csv(synthetic / "cds.csv", index=False)

    out_a, out_b = tmp_path / "a", tmp_path / "b"
    no_fill = run_analysis(synthetic / "aq.csv", synthetic / "met_gap.csv", out_a)
    filled = run_analysis(synthetic / "aq.csv", synthetic / "met_gap.csv", out_b,
                          pblh_fill_csv=synthetic / "cds.csv")
    assert no_fill["pblh_fill"]["used"] is False
    assert filled["pblh_fill"]["hours_filled_from_cds"] == int(gap.sum())
    excl = lambda s: s["coverage"]["feature_availability"]["pblh_mean"]["n_excluded"]  # noqa: E731
    assert excl(filled) < excl(no_fill)
    manifest = json.loads((out_b / "run_manifest.json").read_text())
    assert "pblh_fill_csv" in manifest["inputs"]


def test_import_manual_web_download(tmp_path):
    _write_nc(tmp_path / "7da5094d.nc", "2023-12-01", 24 * 31)
    rec = pblh_cds.import_file(tmp_path / "7da5094d.nc", LAT, LON, tmp_path / "raw")
    assert rec["source"] == "manual_web_download" and rec["hours"] == 744
    assert (tmp_path / "raw" / "blh_2023-12-01_2023-12-31_web.nc").exists()
    assert (tmp_path / "7da5094d.nc").exists()                         # original left in place
    with pytest.raises(FileExistsError):
        pblh_cds.import_file(tmp_path / "7da5094d.nc", LAT, LON, tmp_path / "raw")
    df = pblh_cds.build_point_csv(tmp_path / "raw", LAT, LON, tmp_path / "cds.csv")
    assert len(df) == 744
