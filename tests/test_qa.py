import os, sys
os.environ["STORE"] = "memory"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from datetime import date
from fastapi.testclient import TestClient
from backend.app.main import app, store

SAMPLE = os.path.join(os.path.dirname(__file__), "..", "data", "village_water_assets_sample.csv")
client = TestClient(app)
assert client.post('/auth/login', json={'username': 'admin', 'password': 'correct-horse-battery'}).status_code == 200

def load():
    store.clear()
    with open(SAMPLE, "rb") as f:
        return client.post("/ingest/csv", files={"file": ("s.csv", f, "text/csv")}).json()

def test_ingest_counts_and_planted_flaws():
    r = load()
    assert r["assets_ingested"] == 14 and r["edges_ingested"] == 7
    by = r["qa"]["by_rule"]
    assert by["duplicate_point"] == ["W-V02", "W-V03"]
    assert "W-M02" in by["missing_attributes"]
    assert by["survey_old"] == ["W-L05"]
    assert "W-L05" in by["low_accuracy"] and "W-M02" in by["low_accuracy"]
    assert by["dangling_edge"] == ["E07"]

def test_clean_assets_stay_clean():
    load()
    feats = {f["id"]: f["properties"]["quality_flag"] for f in client.get("/assets").json()["features"]}
    for ok in ("W-S01", "W-P01", "W-T01", "W-V01", "W-M01", "W-L01", "W-L02", "W-L03", "W-L06"):
        assert feats[ok] == "ok", (ok, feats[ok])
    assert client.get("/assets?flagged=true").json()["features"]
    assert len(client.get("/assets?asset_type=valve").json()["features"]) == 3

def test_report_on_demand_and_geojson_ingest():
    load()
    assert client.get("/qa/report").json()["summary"]["assets_flagged"] == 4
    gj = {"type": "FeatureCollection", "features": [{"type": "Feature",
          "geometry": {"type": "Point", "coordinates": [79.4, 13.6]},
          "properties": {"asset_id": "X1", "asset_type": "tank", "accuracy_m": 0.05,
                         "surveyed_at": date.today().isoformat(), "survey_method": "cors_rtk",
                         "material": "RCC", "install_year": 2020, "condition": "good"}}]}
    assert client.post("/ingest/geojson", json=gj).json()["assets_ingested"] == 1
    assert client.get("/assets/X1").json()["properties"]["quality_flag"] == "ok"
    gj["features"][0]["properties"]["asset_type"] = "bogus"
    assert client.post("/ingest/geojson", json=gj).status_code == 422
