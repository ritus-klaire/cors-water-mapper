"""Local browser smoke: install shell, offline reload/queue, recovery sync, point + line. Requires playwright and Chrome."""
import os, subprocess, time, urllib.request
from pathlib import Path
from playwright.sync_api import sync_playwright
root = Path(__file__).resolve().parents[1]
env = dict(os.environ, STORE='memory', AUTH_SECRET='smoke-secret-smoke-secret-smoke-secret', ADMIN_USERNAME='admin', ADMIN_PASSWORD='correct-horse-battery', COOKIE_SECURE='0')
server = subprocess.Popen([os.sys.executable,'-m','uvicorn','backend.app.main:app','--port','8765'],cwd=root,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(100):
        try: urllib.request.urlopen('http://localhost:8765/health'); break
        except Exception: time.sleep(.1)
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path='/usr/bin/google-chrome',headless=True,args=['--no-sandbox'])
        context = browser.new_context(viewport={'width':390,'height':844},geolocation={'latitude':13.6,'longitude':79.4,'accuracy':12},permissions=['geolocation'],accept_downloads=True)
        context.add_init_script("window.CORS_CAPTURE_SECONDS={point:1,vertex:1}")   # repeated-reading captures run 1 s in tests
        page = context.new_page(); page.goto('http://localhost:8765/field');page.wait_for_selector('#login-form');page.fill('#login-user','admin');page.fill('#login-pass','correct-horse-battery');page.click('#login-submit');page.wait_for_selector('#login-overlay',state='detached');page.reload();page.wait_for_function('navigator.serviceWorker.controller !== null')
        page.screenshot(path='/downloads/cors-field-mobile.png',full_page=True)
        context.set_offline(True);page.reload();page.wait_for_selector('#capture');page.fill('#surveyed_by','Local smoke survey');page.click('#capture');page.wait_for_function("document.getElementById('vertices').children.length === 1")
        page.fill('#notes','Offline water valve');page.click('#save');page.wait_for_function("document.getElementById('count').textContent === '1'")
        first_id=page.evaluate('(await outbox.store.all())[0].id' if False else 'async () => (await outbox.store.all())[0].id')
        page.reload();page.wait_for_function("document.getElementById('count').textContent === '1'")
        page.screenshot(path='/downloads/cors-field-offline.png',full_page=True)
        with page.expect_download() as download_info: page.click('#export')
        assert 'cors-pending-' in download_info.value.suggested_filename
        context.set_offline(False);page.click('#sync');page.wait_for_function("document.getElementById('count').textContent === '0'")
        record=page.request.get('http://localhost:8765/assets/'+first_id).json()
        assert record['properties']['notes']=='Offline water valve'
        assert record['properties']['n_readings'] >= 1 and record['properties']['spread_m'] is not None
        assert record['geometry']['coordinates']==[79.4,13.6]
        assert 'low_accuracy' in record['properties']['quality_flag']
        page.select_option('#asset_type','pipeline');page.fill('#surveyed_by','Local smoke survey');page.click('#capture');page.wait_for_function("document.getElementById('vertices').children.length === 1")
        page.click('#save');assert 'two pipeline vertices' in page.locator('#status').inner_text()
        context.set_geolocation({'latitude':13.601,'longitude':79.401,'accuracy':12});page.click('#capture');page.wait_for_function("document.getElementById('vertices').children.length === 2")
        page.click('#save');page.wait_for_function("document.getElementById('save').disabled === false");page.wait_for_function("document.getElementById('count').textContent === '0'")
        assets=page.request.get('http://localhost:8765/assets').json()['features'];assert len(assets)==2
        line=next(f for f in assets if f['geometry']['type']=='LineString');assert line['properties']['accuracy_m']==12
        context.clear_permissions();page.click('#capture');page.wait_for_function("document.getElementById('capture').disabled === false");assert 'permission denied' in page.locator('#gps-status').inner_text().lower()
        print('PASS: offline shell reload, IndexedDB persistence, export, online sync, notes, lon/lat, point + pipeline, low-accuracy QA, permission failure')
        page.set_viewport_size({'width':1280,'height':900});page.goto('http://localhost:8765/field');page.screenshot(path='/downloads/cors-field-desktop.png',full_page=True)
        browser.close()
finally:
    server.terminate();server.wait(timeout=10)
