"""Survey methods: the five the recorder offers, the two that stay import-only, and the source note."""
from fastapi.testclient import TestClient
from backend.app.ingest import METHODS, normalize_asset
from backend.app.main import app, store

client = TestClient(app)
assert client.post('/auth/login', json={'username': 'admin', 'password': 'correct-horse-battery'}).status_code == 200

RECORDER = ['handheld_gps', 'gnss_handheld', 'gnss_rtk', 'digitized_from_map', 'open_source_dataset']
IMPORT_ONLY = ['cors_rtk', 'dgps']

def feat(**props):
    p = {'asset_type': 'valve', 'accuracy_m': 4.0, 'surveyed_at': '2026-12-10', 'surveyed_by': 'test'}
    p.update(props)
    return {'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [79.4, 13.6]}, 'properties': p}

def test_all_seven_methods_are_valid_stored_values():
    assert set(RECORDER + IMPORT_ONLY) == METHODS

def test_each_method_is_accepted_and_counted():
    store.clear()
    for i, m in enumerate(RECORDER + IMPORT_ONLY):
        r = client.post('/ingest/geojson', json={'type': 'FeatureCollection', 'features': [feat(asset_id=f'M-{i}', survey_method=m)]})
        assert r.status_code == 200, (m, r.text)
    sm = client.get('/assets/summary').json()
    assert sm['by_survey_method'] == {m: 1 for m in RECORDER + IMPORT_ONLY}
    assert sm['assets'] == 7

def test_unknown_method_is_rejected():
    store.clear()
    r = client.post('/ingest/geojson', json={'type': 'FeatureCollection', 'features': [feat(asset_id='M-x', survey_method='lidar')]})
    assert r.status_code == 422
    assert 'survey_method' in r.text

def test_source_note_round_trips_for_open_dataset():
    store.clear()
    r = client.post('/ingest/geojson', json={'type': 'FeatureCollection', 'features': [
        feat(asset_id='M-note', survey_method='open_source_dataset', source_note='Bhuvan 2026-11-20')]})
    assert r.status_code == 200, r.text
    assert client.get('/assets/M-note').json()['properties']['source_note'] == 'Bhuvan 2026-11-20'

def test_source_note_is_optional_and_empty_for_phone_gps():
    store.clear()
    client.post('/ingest/geojson', json={'type': 'FeatureCollection', 'features': [
        feat(asset_id='M-gps', survey_method='handheld_gps')]})
    assert client.get('/assets/M-gps').json()['properties']['source_note'] is None

def test_source_note_is_trimmed_and_blank_becomes_null():
    base = {'asset_id': 'M-trim', 'asset_type': 'valve', 'survey_method': 'digitized_from_map'}
    assert normalize_asset(dict(base, source_note='  Bhuvan 2026-11-20  '), {'type': 'Point', 'coordinates': [79.4, 13.6]})['source_note'] == 'Bhuvan 2026-11-20'
    assert normalize_asset(dict(base, source_note='   '), {'type': 'Point', 'coordinates': [79.4, 13.6]})['source_note'] is None
