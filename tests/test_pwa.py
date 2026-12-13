import os
os.environ['STORE'] = 'memory'
from fastapi.testclient import TestClient
from backend.app.main import app, store
client = TestClient(app)
assert client.post('/auth/login', json={'username': 'admin', 'password': 'correct-horse-battery'}).status_code == 200

def test_pwa_routes():
    for path in ['/field', '/manifest.webmanifest', '/sw.js', '/static/queue.js', '/static/field.js', '/static/field.css', '/static/icons/icon-192.png']:
        assert client.get(path).status_code == 200
    assert client.get('/manifest.webmanifest').json()['start_url'] == '/field'
    assert client.get('/sw.js').headers['service-worker-allowed'] == '/'

def test_notes_and_retry_upsert():
    store.clear()
    feature = {'type':'Feature','geometry':{'type':'Point','coordinates':[79.4,13.6]},'properties':{'asset_id':'F-test','asset_type':'valve','survey_method':'handheld_gps','accuracy_m':12.0,'surveyed_at':'2026-10-03','notes':'Roadside access'}}
    for _ in range(2):
        assert client.post('/ingest/geojson',json={'type':'FeatureCollection','features':[feature]}).json()['assets_ingested'] == 1
    assert len(store.all_assets()) == 1
    assert client.get('/assets/F-test').json()['properties']['notes'] == 'Roadside access'
    assert 'low_accuracy' in client.get('/assets/F-test').json()['properties']['quality_flag']

def test_filters_and_summary():
    import pathlib, csv
    store.clear()
    csvp = pathlib.Path(__file__).resolve().parents[1] / "data" / "village_water_assets_sample.csv"
    r = client.post('/ingest/csv', files={'file': ('s.csv', csvp.read_bytes(), 'text/csv')})
    assert r.status_code == 200
    allr = client.get('/assets/summary').json()
    assert allr['assets'] == 14 and allr['flagged'] >= 4
    f = client.get('/assets/facets').json()
    assert 'tank' in f['asset_type'] and f['survey_method']
    t = client.get('/assets/summary?asset_type=tank').json()
    assert t['assets'] == allr['by_type']['tank']
    assert len(client.get('/assets?asset_type=tank').json()['features']) == t['assets']
    fl = client.get('/assets/summary?flagged=true').json()
    assert fl['assets'] == fl['flagged'] == allr['flagged']
    assert client.get('/assets/summary?bbox=0,0,1,1').json()['assets'] == 0
    m = f['survey_method'][0]
    assert client.get('/assets/summary?survey_method='+m).json()['assets'] == allr['by_survey_method'][m]
