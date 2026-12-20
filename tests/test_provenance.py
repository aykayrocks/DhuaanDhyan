import json

import pandas as pd
import pytest

from src import cli
from src.provenance import (
    NON_XKDR_ORIGIN,
    REAL_ORIGIN,
    REAL_SOURCE_URL,
    require_analysis_provenance,
    require_real_provenance,
    sha256_file,
)


def test_process_aq_writes_explicit_unverified_provenance(tmp_path, monkeypatch):
    source_name = "City open-data daily monitor export"
    input_path = tmp_path / "city_data.csv"
    rows = [
        {"timestamp": date, "station": station, "PM2.5": value}
        for date, value in (("2024-01-01", 40), ("2024-01-02", 45))
        for station in ("North", "Central", "South")
    ]
    pd.DataFrame(rows).to_csv(input_path, index=False)
    output = tmp_path / "processed"
    monkeypatch.setattr(cli, "DATA_PROCESSED", output)

    cli.cmd_process_aq(type("Args", (), {
        "input": str(input_path),
        "timestamp_col": None,
        "station_col": None,
        "pm25_col": None,
        "dayfirst": False,
        "daily_input": True,
        "min_stations": 3,
        "source_name": source_name,
    })())

    provenance_path = output / "aq_provenance.json"
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    assert provenance["data_origin"] == NON_XKDR_ORIGIN
    assert provenance["verification_status"] == "unverified"
    assert provenance["source"]["name"] == source_name
    assert provenance["source"]["input_sha256"] == sha256_file(input_path)
    assert provenance["aggregation"]["missing_pm25_values_filled"] is False
    assert "CPCB/XKDR-verified" in " ".join(provenance["limitations"])
    with pytest.raises(SystemExit, match="not independently verified"):
        require_analysis_provenance(provenance_path)
    assert require_analysis_provenance(
        provenance_path, allow_unverified=True
    )["data_origin"] == NON_XKDR_ORIGIN
    with pytest.raises(SystemExit, match="expected"):
        require_real_provenance(provenance_path)


def test_allow_unverified_does_not_bypass_missing_or_invalid_provenance(tmp_path):
    missing = tmp_path / "missing.json"
    with pytest.raises(SystemExit, match="not found"):
        require_analysis_provenance(missing, allow_unverified=True)

    malformed_xkdr = tmp_path / "malformed-xkdr.json"
    malformed_xkdr.write_text(json.dumps({
        "data_origin": REAL_ORIGIN,
        "source": {"url": REAL_SOURCE_URL, "network": "CPCB and Embassy combined"},
    }))
    with pytest.raises(SystemExit, match="incomplete"):
        require_analysis_provenance(malformed_xkdr, allow_unverified=True)

    unknown = tmp_path / "unknown.json"
    unknown.write_text(json.dumps({"data_origin": "synthetic"}))
    with pytest.raises(SystemExit, match="Unrecognized"):
        require_analysis_provenance(unknown, allow_unverified=True)
