"""Tests for the XKDR ingestion/processing code.

The frames below are SCHEMA-SHAPED TEST FIXTURES built in tmp_path (collected_at, station_id,
parameter_name, value, as documented by XKDR). They are not observations and never leave tmp_path.
"""
import json

import numpy as np
import pandas as pd
import pytest

from src.ingestion import xkdr
from src.ingestion.diagnose_pblh import analyze_gaps, interpret
from src.models.baseline import evaluate
from src.preprocessing.meteo import daily_meteo_ist
from src.preprocessing.xkdr import _stuck_share, build_daily, normalize_pm25, process
from src.provenance import REAL_ORIGIN, require_real_provenance, sha256_file


def _hourly(stations, start, days, value=100.0, drop_hours=None):
    rows = []
    for s in stations:
        for t in pd.date_range(start, periods=24 * days, freq="h"):
            if drop_hours and s in drop_hours and t.hour < drop_hours[s]:
                continue
            rows.append({"collected_at": t, "station_id": s, "parameter_name": "PM2.5",
                         "value": value, "unit": "µg/m³"})
    return pd.DataFrame(rows)


# ---------- downloader ----------
def test_month_windows_clip():
    assert list(xkdr.month_windows("2022-01-15", "2022-03-10")) == [
        ("2022-01-15", "2022-01-31"), ("2022-02-01", "2022-02-28"), ("2022-03-01", "2022-03-10")]


def test_missing_key_message(monkeypatch):
    monkeypatch.delenv(xkdr.KEY_ENV, raising=False)
    with pytest.raises(xkdr.ApiKeyMissing) as e:
        xkdr.get_api_key()
    assert "airquality.xkdr.org/signup" in str(e.value)


class FakeResp:
    def __init__(self, text, headers=None, status=200):
        self.text, self.content, self.status_code = text, text.encode(), status
        self.headers, self.url = headers or {}, "https://airquality.xkdr.org/v1/x?a=b"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise xkdr.requests.HTTPError(f"HTTP {self.status_code}")


def test_download_saves_verbatim_and_never_stores_key(tmp_path, monkeypatch):
    monkeypatch.setenv(xkdr.KEY_ENV, "SECRET_TEST_KEY")
    body = "collected_at,station_id,parameter_name,value\n2022-01-01 00:00:00,site_1,PM2.5,50\n"
    seen = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        seen["auth"] = headers["Authorization"]
        return FakeResp(body, {"X-Row-Count": "1", "X-Truncated": "false"})

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    m = xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path)
    f = tmp_path / "measurements_pm25_delhi_cpcb_caaqm_2022-01.csv"
    assert f.read_bytes() == body.encode()                       # byte-for-byte
    assert seen["auth"] == "Bearer SECRET_TEST_KEY"
    assert "SECRET_TEST_KEY" not in json.dumps(m)                # key not in manifest
    assert all(p.name != "x" for p in tmp_path.iterdir())
    assert m["source_filter"] == "cpcb_caaqm"
    entry = next(item for item in m["files"] if item["file"] == f.name)
    assert entry["sha256"] == sha256_file(f) and entry["rows"] == 1
    # second run must not overwrite raw files
    calls = []
    monkeypatch.setattr(xkdr.requests, "get", lambda *a, **k: calls.append(k["params"]) or
                        FakeResp("x", {}))
    xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path)
    assert all(c.get("agg") != "raw" for c in calls)            # no measurement re-download
    assert f.read_bytes() == body.encode()


@pytest.mark.parametrize("hdr", [
    {"X-Truncated": "true"},
    {"X-Truncated": "false", "X-Row-Count": "2"},
    {"X-Truncated": "false", "Content-Length": "999"},
    {"X-Truncated": "false"},
    {},
])
def test_truncated_or_incomplete_responses_are_not_saved(tmp_path, monkeypatch, hdr):
    monkeypatch.setenv(xkdr.KEY_ENV, "k")

    def fake_get(url, params=None, **kwargs):
        body = "collected_at,station_id,parameter_name,value\n2022-01-01 00:00:00,site_1,PM2.5,50\n"
        if url.endswith("/v1/measurements"):
            return FakeResp(body, hdr)
        return FakeResp("metadata\n")

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    with pytest.raises(RuntimeError):
        xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path)
    assert not list(tmp_path.glob("measurements_*"))
    assert not list(tmp_path.glob("*.part"))


def test_legitimate_custom_key_response_with_10000_rows_is_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv(xkdr.KEY_ENV, "custom-test-key")
    header = "collected_at,station_id,parameter_name,value\n"
    row = "2022-01-01 00:00:00,site_1,PM2.5,50\n"
    body = header + row * 10_000

    def fake_get(url, params=None, **kwargs):
        if url.endswith("/v1/measurements"):
            return FakeResp(body, {"X-Row-Count": "10000", "X-Truncated": "false"})
        return FakeResp("metadata\n")

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    manifest = xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path)
    measurement = tmp_path / "measurements_pm25_delhi_cpcb_caaqm_2022-01.csv"
    assert measurement.read_text(encoding="utf-8") == body
    entry = next(item for item in manifest["files"] if item["file"] == measurement.name)
    assert entry["rows"] == 10_000


def test_transient_http_error_is_retried(monkeypatch):
    responses = [FakeResp("temporary failure\n", status=503), FakeResp("ok\n")]
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        return responses.pop(0)

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    monkeypatch.setattr(xkdr.time, "sleep", lambda *_: None)
    response = xkdr._get("/v1/meta", {}, "test-key")
    assert response.status_code == 200 and len(calls) == 2


def test_transient_connection_error_is_retried(monkeypatch):
    calls = []

    def fake_get(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise xkdr.requests.ConnectionError("temporary network failure")
        return FakeResp("ok\n")

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    monkeypatch.setattr(xkdr.time, "sleep", lambda *_: None)
    assert xkdr._get("/v1/meta", {}, "test-key").status_code == 200
    assert len(calls) == 2


def test_final_http_error_never_saves_monthly_data(tmp_path, monkeypatch):
    monkeypatch.setenv(xkdr.KEY_ENV, "k")
    calls = {"measurements": 0}

    def fake_get(url, params=None, **kwargs):
        if url.endswith("/v1/measurements"):
            calls["measurements"] += 1
            return FakeResp("service unavailable\n", status=503)
        return FakeResp("metadata\n")

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    monkeypatch.setattr(xkdr.time, "sleep", lambda *_: None)
    with pytest.raises(xkdr.requests.HTTPError):
        xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path)
    assert calls["measurements"] == 3
    assert not list(tmp_path.glob("measurements_*"))


def test_failed_forced_download_preserves_existing_raw_month(tmp_path, monkeypatch):
    monkeypatch.setenv(xkdr.KEY_ENV, "k")
    measurement = tmp_path / "measurements_pm25_delhi_cpcb_caaqm_2022-01.csv"
    original = b"previous verified raw contents\n"
    measurement.write_bytes(original)

    def fake_get(url, params=None, **kwargs):
        if url.endswith("/v1/measurements"):
            return FakeResp("bad,header\npartial\n", {"X-Truncated": "false"})
        return FakeResp("metadata\n")

    monkeypatch.setattr(xkdr.requests, "get", fake_get)
    with pytest.raises(RuntimeError, match="unrecognized header"):
        xkdr.download_pm25("2022-01-01", "2022-01-31", tmp_path, force=True)
    assert measurement.read_bytes() == original


def test_http_auth_error_is_explicit(monkeypatch):
    monkeypatch.setattr(xkdr.requests, "get", lambda *a, **k: FakeResp("denied\n", status=401))
    with pytest.raises(PermissionError, match="HTTP 401"):
        xkdr._get("/v1/measurements", {}, "bad-key")


# ---------- schema / source validation ----------
def test_rejects_embassy_and_wrong_units_and_sources():
    df = _hourly(["site_1", "DS1010001"], "2022-01-01", 1)
    with pytest.raises(ValueError, match="Embassy"):
        normalize_pm25(df)
    bad_unit = _hourly(["site_1"], "2022-01-01", 1).assign(unit="ppb")
    with pytest.raises(ValueError, match="units"):
        normalize_pm25(bad_unit)
    bad_src = _hourly(["site_1"], "2022-01-01", 1).assign(source="us_embassy")
    with pytest.raises(ValueError, match="Non-CPCB"):
        normalize_pm25(bad_src)
    with pytest.raises(ValueError, match="Unrecognised"):
        normalize_pm25(pd.DataFrame({"a": [1]}))


def test_unit_spelling_variants_and_non_pm25_filtered():
    df = pd.concat([_hourly(["site_1"], "2022-01-01", 1).assign(unit="ug/m3"),
                    _hourly(["site_1"], "2022-01-01", 1).assign(parameter_name="PM10", value=999)])
    out, notes = normalize_pm25(df)
    assert notes["rows_dropped_non_pm25"] == 24 and (out["pm25"] == 100).all()


def test_stuck_run_requires_same_station_value_and_consecutive_hour():
    gap = pd.DataFrame({
        "station": ["A"] * 4,
        "timestamp": pd.to_datetime(["2022-01-01 00:00", "2022-01-01 01:00",
                                     "2022-01-01 03:00", "2022-01-01 04:00"]),
        "pm25": [50.0] * 4,
    })
    assert _stuck_share(gap, run_len=3) == 0.0

    consecutive = gap.iloc[[0, 1, 2]].copy()
    consecutive["timestamp"] = pd.date_range("2022-01-01", periods=3, freq="h")
    assert _stuck_share(consecutive, run_len=3) == 1.0

    changed_value = consecutive.copy()
    changed_value.loc[2, "pm25"] = 51.0
    assert _stuck_share(changed_value, run_len=3) == 0.0

    changed_station = consecutive.copy()
    changed_station.loc[2, "station"] = "B"
    assert _stuck_share(changed_station, run_len=3) == 0.0


# ---------- daily aggregation, thresholds, no silent filling ----------
def test_daily_thresholds_missing_days_and_counts():
    # day 1: 3 stations full; day 2: only 2 stations; day 3: no data at all; station C short on day 1? no.
    d1 = _hourly(["A", "B", "C"], "2022-01-01", 1)
    d2 = _hourly(["A", "B"], "2022-01-02", 1)
    d4 = _hourly(["A", "B", "C"], "2022-01-04", 1, value=50.0)
    std = pd.concat([d1, d2, d4]).rename(columns={"collected_at": "timestamp", "station_id": "station",
                                                  "value": "pm25"})
    city, _ = build_daily(std, "2022-01-01", "2022-01-05", min_stations=3, min_hours=16)
    by = city.set_index("date")
    assert by.loc["2022-01-01", "pm25"] == 100 and by.loc["2022-01-01", "n_valid_hours"] == 72
    assert np.isnan(by.loc["2022-01-02", "pm25"]) and by.loc["2022-01-02", "n_stations"] == 2
    assert np.isnan(by.loc["2022-01-03", "pm25"]) and by.loc["2022-01-03", "n_stations_any_obs"] == 0
    assert np.isnan(by.loc["2022-01-05", "pm25"])           # beyond data: still NaN, not filled
    assert len(city) == 5 and city["valid_day"].sum() == 2


def test_partial_station_day_excluded():
    df = _hourly(["A", "B", "C"], "2022-01-01", 1, drop_hours={"C": 12})  # C has only 12 h
    std = df.rename(columns={"collected_at": "timestamp", "station_id": "station", "value": "pm25"})
    city, _ = build_daily(std, "2022-01-01", "2022-01-01", min_stations=3, min_hours=16)
    assert np.isnan(city["pm25"].iloc[0]) and city["n_stations"].iloc[0] == 2


def test_process_end_to_end_writes_provenance_only_where_told(tmp_path):
    raw = tmp_path / "raw"; raw.mkdir()
    _hourly(["A", "B", "C", "D", "E"], "2022-01-01", 3).to_csv(
        raw / "measurements_pm25_delhi_cpcb_caaqm_2022-01.csv", index=False)
    prov = process(raw, tmp_path / "proc", "2022-01-01", "2022-01-05", min_stations=5)
    assert prov["data_origin"] == REAL_ORIGIN and prov["stations"]["n_stations"] == 5
    assert prov["coverage"]["n_valid_days"] == 3 and prov["coverage"]["n_missing_days"] == 2
    assert "CC BY 4.0" in prov["source"]["licence"]
    assert (tmp_path / "proc" / "city_daily_pm25.csv").exists()
    assert require_real_provenance(tmp_path / "proc" / "aq_provenance.json")["data_origin"] == REAL_ORIGIN


def test_analysis_gate_refuses_unverified(tmp_path):
    (tmp_path / "p.json").write_text(json.dumps({"data_origin": "synthetic"}))
    with pytest.raises(SystemExit):
        require_real_provenance(tmp_path / "p.json")
    with pytest.raises(SystemExit):
        require_real_provenance(tmp_path / "absent.json")


# ---------- PBLH handling ----------
def _met(days, pblh_missing_from=None):
    t = pd.date_range("2024-01-01 00:00", periods=24 * days, freq="h")  # UTC
    m = pd.DataFrame({"time": t, "temperature_2m": 15.0, "relative_humidity_2m": 60.0,
                      "wind_speed_10m": 2.0, "wind_direction_10m": 270.0, "surface_pressure": 990.0,
                      "precipitation": 0.0, "boundary_layer_height": 500.0})
    if pblh_missing_from is not None:
        m.loc[m["time"] >= pblh_missing_from, "boundary_layer_height"] = np.nan
    return m


def test_pblh_gap_is_never_imputed_and_partial_days_are_nan():
    m = _met(10, pblh_missing_from="2024-01-06 05:00")
    d = daily_meteo_ist(m).set_index("date")
    assert d["pblh_mean"].dropna().eq(500).all()                # no invented values
    assert d["ventilation"].isna().sum() >= 4 and d["pblh_mean"].isna().sum() >= 4
    assert d["wind_speed_mean"].notna().all()                   # other variables unaffected


def test_gap_analysis_describes_block():
    m = _met(10, pblh_missing_from="2024-01-06 00:00")
    g = analyze_gaps(m)
    assert g["n_blocks"] == 1 and g["ends_at_last_row"] and g["other_columns_missing_in_same_rows"] == 0
    assert any("PBLH availability" in n for n in interpret(g, None))
    assert interpret(analyze_gaps(_met(3)), None) == ["No PBLH gap in this file."]


def test_models_report_exclusions():
    days = pd.date_range("2022-01-01", periods=300)
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"date": days, "pm25": rng.uniform(40, 200, 300), "temp_mean": rng.normal(20, 5, 300),
                       "rh_mean": rng.uniform(30, 90, 300), "wind_speed_mean": rng.uniform(1, 4, 300),
                       "pressure_mean": 990.0, "precip_sum": 0.0,
                       "pblh_mean": rng.uniform(200, 900, 300), "ventilation": rng.uniform(300, 3000, 300)})
    df.loc[150:, ["pblh_mean", "ventilation"]] = np.nan          # PBLH gap
    df = df.drop(index=[40, 41])                                 # missing PM2.5 days
    res = evaluate(df)["feature_sets"]
    assert res["meteo_with_pblh"]["days_excluded"] > 100         # gap explicitly reported
    assert res["meteo_no_pblh"]["days_used"] > res["meteo_with_pblh"]["days_used"]
