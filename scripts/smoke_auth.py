"""Browser check of login + offline queue surviving an expired login. Requires playwright and Chrome.
Run from the repo root: python scripts/smoke_auth.py   (screenshots go to /tmp/cors-shots)"""
import os, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
root = Path(__file__).resolve().parents[1]; out = Path('/tmp/cors-shots'); out.mkdir(exist_ok=True)
B = 'http://localhost:8766'; PW = 'correct-horse-battery'
env = dict(os.environ, STORE='memory', AUTH_SECRET='smoke-secret-smoke-secret-smoke-secret', ADMIN_USERNAME='admin', ADMIN_PASSWORD=PW, COOKIE_SECURE='0')
server = subprocess.Popen([os.sys.executable, '-m', 'uvicorn', 'backend.app.main:app', '--port', '8766'], cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
def login(page, user='admin', pw=PW):
    page.wait_for_selector('#login-form'); page.fill('#login-user', user); page.fill('#login-pass', pw); page.click('#login-submit')
try:
    for _ in range(100):
        try: urllib.request.urlopen(B + '/health'); break
        except Exception: time.sleep(.1)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/usr/bin/google-chrome', headless=True, args=['--no-sandbox'])
        # 1. admin loads sample data, map asks for login, wrong password shown, then data appears
        ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
        page = ctx.new_page(); page.goto(B + '/'); page.wait_for_selector('#login-form')
        page.screenshot(path=str(out / '1-map-login.png'))
        login(page, pw='wrong-password-here'); page.wait_for_function("document.getElementById('login-error').textContent.length > 0")
        page.screenshot(path=str(out / '2-map-login-wrong.png'))
        page.fill('#login-pass', PW); page.click('#login-submit'); page.wait_for_selector('#login-overlay', state='detached')
        assert ctx.request.post(B + '/ingest/csv', multipart={'file': {'name': 's.csv', 'mimeType': 'text/csv', 'buffer': (root / 'data/village_water_assets_sample.csv').read_bytes()}}).ok
        page.reload(); page.wait_for_function("document.getElementById('summary').textContent.startsWith('14 assets')"); page.wait_for_selector('#who:not(:empty)')
        page.wait_for_timeout(1500); page.screenshot(path=str(out / '3-map-after-login.png'))
        # 2. field recorder: saved offline, login expires, sync asks for login, nothing lost
        ctx2 = browser.new_context(viewport={'width': 390, 'height': 844}, geolocation={'latitude': 13.6, 'longitude': 79.4, 'accuracy': 8.5}, permissions=['geolocation'])
        ctx2.add_init_script("window.CORS_CAPTURE_SECONDS={point:1,vertex:1}")
        r = ctx.request.post(B + '/auth/users', data={'username': 'ravi', 'password': 'field-worker-pass-1', 'role': 'collector'}); assert r.status == 201, r.text()
        f = ctx2.new_page(); f.goto(B + '/field'); f.wait_for_selector('#login-form')
        f.screenshot(path=str(out / '4-field-login.png'))
        login(f, 'ravi', 'field-worker-pass-1'); f.wait_for_selector('#login-overlay', state='detached')
        f.reload(); f.wait_for_function('navigator.serviceWorker.controller !== null')
        ctx2.set_offline(True); f.fill('#surveyed_by', 'Ravi'); f.click('#capture'); f.wait_for_function("document.getElementById('vertices').children.length === 1")
        f.fill('#notes', 'Saved before login expiry'); f.click('#save'); f.wait_for_function("document.getElementById('count').textContent === '1'")
        ctx2.clear_cookies()                       # the login expires while offline
        ctx2.set_offline(False)   # the browser's online event triggers the sync by itself
        f.wait_for_selector('#login-form'); assert f.locator('#count').inner_text() == '1'
        assert 'Login needed' in f.locator('#status').inner_text()
        f.screenshot(path=str(out / '5-field-expired-queue-kept.png'))
        f.reload(); f.wait_for_selector('#login-form')  # even after a reload the record is still queued
        login(f, 'ravi', 'field-worker-pass-1'); f.wait_for_selector('#login-overlay', state='detached')
        f.wait_for_function("document.getElementById('count').textContent === '0'", timeout=15000)
        feats = ctx.request.get(B + '/assets').json()['features']
        assert any(x['properties'].get('notes') == 'Saved before login expiry' for x in feats), 'record did not reach server'
        f.screenshot(path=str(out / '6-field-synced.png'))
        # 3. collector cannot use admin-only upload
        assert ctx2.request.post(B + '/ingest/csv', multipart={'file': {'name': 's.csv', 'mimeType': 'text/csv', 'buffer': b'x'}}).status == 403
        print('PASS: login overlay, wrong password message, map data after login, offline record kept through login expiry and synced after re-login, role limit')
        browser.close()
finally:
    server.terminate(); server.wait(timeout=10)
