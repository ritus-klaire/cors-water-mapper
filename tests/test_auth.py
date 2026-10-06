import time
import jwt
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from backend.app import auth
from backend.app.main import app, store

ADMIN = {'username': 'admin', 'password': 'correct-horse-battery'}
FEATURE = {'type': 'FeatureCollection', 'features': [{'type': 'Feature', 'geometry': {'type': 'Point', 'coordinates': [79.4, 13.6]},
  'properties': {'asset_id': 'F-auth1', 'asset_type': 'valve', 'survey_method': 'handheld_gps', 'accuracy_m': 3.0, 'surveyed_at': '2026-10-04'}}]}

def fresh(creds=None):
    c = TestClient(app)
    if creds: assert c.post('/auth/login', json=creds).status_code == 200
    return c

def make_user(role, name=None):
    name = name or f'user_{role}'
    admin = fresh(ADMIN)
    r = admin.post('/auth/users', json={'username': name, 'password': 'long-enough-pass-1', 'role': role})
    assert r.status_code in (201, 409)
    return fresh({'username': name, 'password': 'long-enough-pass-1'})

PUBLIC = {'/health', '/', '/field', '/manifest.webmanifest', '/sw.js', '/static', '/auth/login', '/auth/token', '/auth/logout'}

def test_every_data_route_requires_login():
    """Fails if someone adds an endpoint and forgets the auth dependency."""
    anon = TestClient(app)
    checked = 0
    for r in app.routes:
        if not isinstance(r, APIRoute) or r.path in PUBLIC or r.path in ('/docs', '/openapi.json', '/redoc'): continue
        path = r.path.replace('{asset_id}', 'x').replace('{username}', 'x')
        for m in r.methods - {'HEAD', 'OPTIONS'}:
            resp = anon.request(m, path)
            assert resp.status_code == 401, f'{m} {r.path} -> {resp.status_code}'
            checked += 1
    assert checked >= 8

def test_health_and_shells_are_public():
    anon = TestClient(app)
    for p in ['/health', '/field', '/', '/sw.js', '/static/auth.js', '/manifest.webmanifest']:
        assert anon.get(p).status_code == 200, p
    assert 'features' not in anon.get('/field').text

def test_login_and_logout():
    c = fresh()
    assert c.post('/auth/login', json={**ADMIN, 'password': 'nope'}).status_code == 401
    assert c.post('/auth/login', json={'username': 'ghost', 'password': 'nope'}).status_code == 401
    r = c.post('/auth/login', json=ADMIN)
    assert r.status_code == 200 and r.json()['role'] == 'admin'
    assert 'httponly' in r.headers['set-cookie'].lower() and 'samesite=strict' in r.headers['set-cookie'].lower()
    assert c.get('/auth/me').json()['username'] == 'admin'
    c.post('/auth/logout')
    assert c.get('/auth/me').status_code == 401

def test_cookie_is_secure_by_default(monkeypatch):
    monkeypatch.delenv('COOKIE_SECURE')
    r = TestClient(app).post('/auth/login', json=ADMIN)
    assert 'secure' in r.headers['set-cookie'].lower()

def test_roles():
    store.clear()
    viewer, collector = make_user('viewer'), make_user('collector')
    assert viewer.get('/assets').status_code == 200
    assert viewer.post('/ingest/geojson', json=FEATURE).status_code == 403
    assert collector.post('/ingest/geojson', json=FEATURE).status_code == 200
    assert collector.get('/assets/F-auth1').status_code == 200
    assert collector.post('/ingest/csv', files={'file': ('a.csv', b'x', 'text/csv')}).status_code == 403
    assert collector.post('/auth/users', json={'username': 'sneaky', 'password': 'long-enough-pass-1', 'role': 'admin'}).status_code == 403
    assert collector.get('/auth/users').status_code == 403

def test_admin_user_management():
    admin = fresh(ADMIN)
    assert admin.post('/auth/users', json={'username': 'ab', 'password': 'long-enough-pass-1'}).status_code == 422
    assert admin.post('/auth/users', json={'username': 'shortpw', 'password': 'short'}).status_code == 422
    assert admin.post('/auth/users', json={'username': 'badrole', 'password': 'long-enough-pass-1', 'role': 'root'}).status_code == 422
    assert admin.post('/auth/users', json={'username': 'tmpuser', 'password': 'long-enough-pass-1'}).status_code == 201
    assert admin.post('/auth/users', json={'username': 'TMPUSER', 'password': 'long-enough-pass-1'}).status_code == 409
    assert 'password_hash' not in admin.get('/auth/users').text
    tmp = fresh({'username': 'tmpuser', 'password': 'long-enough-pass-1'})
    assert tmp.get('/assets').status_code == 200
    assert admin.post('/auth/users/tmpuser/disable').status_code == 200
    assert tmp.get('/assets').status_code == 401          # existing session dies when the account is disabled
    assert TestClient(app).post('/auth/login', json={'username': 'tmpuser', 'password': 'long-enough-pass-1'}).status_code == 401
    assert admin.post('/auth/users/admin/disable').status_code == 422

def test_bad_tokens_rejected():
    secret = 'test-secret-test-secret-test-secret-123'
    c = TestClient(app)
    now = int(time.time())
    expired = jwt.encode({'sub': 'admin', 'role': 'admin', 'exp': now - 10}, secret, algorithm='HS256')
    forged = jwt.encode({'sub': 'admin', 'role': 'admin', 'exp': now + 999}, 'x' * 40, algorithm='HS256')
    none_alg = jwt.encode({'sub': 'admin', 'role': 'admin', 'exp': now + 999}, None, algorithm='none')
    for t in (expired, forged, none_alg, 'garbage'):
        assert c.get('/assets', headers={'Authorization': 'Bearer ' + t}).status_code == 401
    good = auth.make_token('admin', 'viewer')   # role claim is ignored; the stored role wins
    r = c.get('/auth/me', headers={'Authorization': 'Bearer ' + good})
    assert r.json()['role'] == 'admin'

def test_swagger_form_login():
    r = TestClient(app).post('/auth/token', data={'username': 'admin', 'password': ADMIN['password']})
    assert r.status_code == 200
    assert TestClient(app).get('/assets', headers={'Authorization': 'Bearer ' + r.json()['access_token']}).status_code == 200

def test_throttle():
    c = TestClient(app)
    auth._fails.clear()
    codes = [c.post('/auth/login', json={'username': 'victim', 'password': 'wrong'}).status_code for _ in range(10)]
    assert codes[:8] == [401] * 8 and codes[8] == 429
    auth._fails.clear()

def test_passwords_are_hashed_and_secret_required(monkeypatch):
    assert 'correct-horse' not in store.get_user('admin')['password_hash']
    assert auth.verify_password('abc', auth.hash_password('abc')) and not auth.verify_password('abd', auth.hash_password('abc'))
    monkeypatch.setenv('AUTH_SECRET', 'short')
    with pytest.raises(RuntimeError): auth.check_config()

def test_change_password():
    admin = fresh(ADMIN); admin.post('/auth/users', json={'username': 'pwuser', 'password': 'long-enough-pass-1'})
    u = fresh({'username': 'pwuser', 'password': 'long-enough-pass-1'})
    assert u.post('/auth/password', json={'current_password': 'bad', 'new_password': 'another-long-pass-2'}).status_code == 401
    assert u.post('/auth/password', json={'current_password': 'long-enough-pass-1', 'new_password': 'short'}).status_code == 422
    assert u.post('/auth/password', json={'current_password': 'long-enough-pass-1', 'new_password': 'another-long-pass-2'}).status_code == 200
    assert TestClient(app).post('/auth/login', json={'username': 'pwuser', 'password': 'long-enough-pass-1'}).status_code == 401
    assert TestClient(app).post('/auth/login', json={'username': 'pwuser', 'password': 'another-long-pass-2'}).status_code == 200
