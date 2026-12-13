"""Repeated phone GPS readings: summary fields, the 10 m low-accuracy rule, map bands."""
import os, re, sys
os.environ["STORE"] = "memory"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from datetime import date
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.app import qa
from backend.app.ingest import normalize_asset
from backend.app.main import app, store

POINT = {"type": "Point", "coordinates": [79.4, 13.6]}

def props(**kw):
    base = dict(asset_id="P-read", asset_type="valve", survey_method="handheld_gps", accuracy_m=4.2,
                n_readings=47, spread_m=0.8, surveyed_at=date.today().isoformat(), surveyed_by="field",
                material="cast_iron", diameter_mm=80, install_year=2019, condition="good")
    base.update(kw)
    return base

def test_summary_fields_round_trip_and_stay_optional():
    a = normalize_asset(props(), POINT)
    assert a["n_readings"] == 47 and a["spread_m"] == 0.8
    b = normalize_asset(props(asset_id="P-walked", n_readings=None, spread_m=None), POINT)
    assert b["n_readings"] is None and b["spread_m"] is None

@pytest.mark.parametrize("bad", [0, -1, 1.5, "abc"])
def test_bad_reading_counts_are_rejected(bad):
    with pytest.raises(ValueError, match="n_readings"):
        normalize_asset(props(n_readings=bad), POINT)

def test_negative_or_text_spread_is_rejected():
    for bad in (-0.5, "abc"):
        with pytest.raises(ValueError, match="spread_m"):
            normalize_asset(props(spread_m=bad), POINT)

def test_low_accuracy_rule_starts_at_ten_metres():
    assert qa.MAX_ACCURACY_M == 10.0
    ok = normalize_asset(props(accuracy_m=9.9), POINT)
    bad = normalize_asset(props(asset_id="P-12", accuracy_m=10.1), {"type": "Point", "coordinates": [79.41, 13.61]})
    missing = normalize_asset(props(asset_id="P-none", accuracy_m=None), {"type": "Point", "coordinates": [79.42, 13.62]})
    flags = qa.check_assets([ok, bad, missing], date.today())
    assert flags["P-read"] == []
    assert flags["P-12"] == ["low_accuracy"]
    assert flags["P-none"] == ["low_accuracy"]

def test_api_returns_summary_fields_and_accuracy_bands():
    store.clear()
    client = TestClient(app)
    assert client.post("/auth/login", json={"username": "admin", "password": "correct-horse-battery"}).status_code == 200
    gj = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": POINT, "properties": props()},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [79.401, 13.601]},
         "properties": props(asset_id="P-red", accuracy_m=18.0, n_readings=20, spread_m=3.5)},
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [79.402, 13.602]},
         "properties": props(asset_id="P-map", survey_method="digitized_from_map", accuracy_m=None,
                             n_readings=None, spread_m=None)},
    ]}
    assert client.post("/ingest/geojson", json=gj).json()["assets_ingested"] == 3
    f = client.get("/assets/P-read").json()["properties"]
    assert f["n_readings"] == 47 and f["spread_m"] == 0.8 and f["quality_flag"] == "ok"
    sm = client.get("/assets/summary").json()
    assert sm["accuracy_bands"] == {"green": 1, "amber": 0, "red": 1, "unknown": 1}
    assert sm["readings"] == {"assets_with_readings": 2, "total": 67}
    assert "low_accuracy" in client.get("/assets/P-red").json()["properties"]["quality_flag"]
    assert "low_accuracy" in client.get("/assets/P-map").json()["properties"]["quality_flag"]

def test_migration_005_is_additive():
    sql = (Path(__file__).resolve().parents[1] / "db/migrations/005_repeated_readings.sql").read_text()
    assert "ADD COLUMN IF NOT EXISTS n_readings" in sql
    assert "ADD COLUMN IF NOT EXISTS spread_m" in sql
    assert "DROP" not in sql.upper()
    assert "DELETE" not in sql.upper()

def test_postgis_sql_carries_the_summary_columns():
    """The PostGIS path cannot run without a database, so guard its SQL text instead."""
    from backend.app.store import COLS
    src = (Path(__file__).resolve().parents[1] / "backend/app/store.py").read_text()
    insert = src[src.index("INSERT INTO assets"):src.index("ON CONFLICT (asset_id)")]
    placeholders = set(re.findall(r"%\((\w+)\)s", insert))
    asset = normalize_asset(props(), POINT)
    assert placeholders <= set(asset) | {"g"}, placeholders - set(asset)
    assert {"n_readings", "spread_m"} <= placeholders
    assert "n_readings" in COLS and "spread_m" in COLS
    assert "n_readings=EXCLUDED.n_readings" in src and "spread_m=EXCLUDED.spread_m" in src
    assert "ALTER TABLE assets ADD COLUMN IF NOT EXISTS n_readings" in src
