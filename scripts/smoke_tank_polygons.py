"""Local-only polygon browser smoke. Requires playwright + Chrome.
Uses an isolated in-memory API, mocked GPS and temporary browser storage.
No production server/database is contacted. Tile requests are blocked for this test.
"""
import os, subprocess, time, socket
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
SHOTS=ROOT/'test-artifacts';SHOTS.mkdir(exist_ok=True)
with socket.socket() as s:
    s.bind(('127.0.0.1',0));port=s.getsockname()[1]
BASE=f'http://127.0.0.1:{port}'
env={**os.environ,'STORE':'memory','AUTH_SECRET':'local-browser-test-secret-0123456789012345',
     'ADMIN_USERNAME':'admin','ADMIN_PASSWORD':'browser-test-password-1','COOKIE_SECURE':'0'}
server=subprocess.Popen([os.sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/google-chrome'),headless=True,args=['--no-sandbox'])
        ctx=browser.new_context(viewport={'width':390,'height':844},permissions=['geolocation'],geolocation={'latitude':13.6,'longitude':79.403,'accuracy':6})
        ctx.route('https://tile.openstreetmap.org/**',lambda r:r.abort())
        page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        for _ in range(80):
            try: page.goto(BASE+'/field');break
            except Exception: time.sleep(.1)
        page.fill('#login-user','admin');page.fill('#login-pass',env['ADMIN_PASSWORD']);page.click('#login-submit')
        page.wait_for_selector('#login-overlay',state='detached')
        page.evaluate('navigator.serviceWorker.ready');page.wait_for_function('navigator.serviceWorker.controller !== null')
        # Real offline reload proves local Leaflet and field-shell assets are cached.
        ctx.set_offline(True);page.reload();page.wait_for_function('typeof L !== "undefined" && typeof TankGeometry !== "undefined"')
        page.select_option('#asset_type','tank');page.select_option('#tank_geometry','polygon');page.fill('#surveyed_by','Polygon browser test')
        page.fill('#material','RCC');page.fill('#install_year','2020');page.select_option('#condition','good')
        page.locator('#tank-map').scroll_into_view_if_needed();box=page.locator('#tank-map').bounding_box()
        for x,y in [(90,80),(260,80),(260,230),(90,230)]:page.mouse.click(box['x']+x,box['y']+y)
        page.click('#close-polygon');assert 'Closed polygon: 4 corners' in page.inner_text('#polygon-status')
        page.screenshot(path=str(SHOTS/'tank-field-closed.png'),full_page=True)
        page.click('#save');page.wait_for_function('document.getElementById("count").textContent === "1"')
        row=page.evaluate('outbox.store.all()');feature=row[0]['feature'];ring=feature['geometry']['coordinates'][0]
        assert feature['geometry']['type']=='Polygon' and len(ring)==5 and ring[0]==ring[-1]
        assert feature['properties']['survey_method']=='digitized_from_map' and feature['properties']['accuracy_m'] is None
        page.reload();page.wait_for_function('document.getElementById("count").textContent === "1"')
        assert page.evaluate('outbox.store.all()')[0]['feature']==feature
        page.screenshot(path=str(SHOTS/'tank-offline-queue.png'),full_page=True)
        ctx.set_offline(False);page.wait_for_function('document.getElementById("count").textContent === "0"')
        fc=ctx.request.get(BASE+'/assets').json();assert len(fc['features'])==1
        stored=fc['features'][0];assert stored['geometry']['type']=='Polygon' and stored['properties']['quality_flag']=='low_accuracy'
        # GPS point and pipeline remain available in the same field build.
        page.select_option('#asset_type','valve');page.click('#capture');page.wait_for_function('fixes.length === 1');page.click('#save')
        page.wait_for_function('document.getElementById("count").textContent === "0"')
        page.select_option('#asset_type','pipeline');page.click('#capture');page.wait_for_function('fixes.length === 1')
        ctx.set_geolocation({'latitude':13.6003,'longitude':79.4033,'accuracy':7});page.click('#capture');page.wait_for_function('fixes.length === 2');page.click('#save')
        page.wait_for_function('document.getElementById("count").textContent === "0"')
        # Add a separated clean polygon for red/green rendering comparison.
        import copy
        clean=copy.deepcopy(feature);clean['properties'].update(asset_id='T-clean',survey_method='dgps',accuracy_m=.3)
        clean['geometry']['coordinates']=[[[c[0]+.001,c[1]] for c in ring]]
        assert ctx.request.post(BASE+'/ingest/geojson',data={'type':'FeatureCollection','features':[clean]}).status==200
        page.set_viewport_size({'width':1280,'height':900});page.goto(BASE+'/');page.wait_for_function('document.getElementById("summary").textContent.includes("assets shown")')
        page.select_option('#f_type','tank');page.wait_for_function('document.getElementById("summary").textContent.startsWith("2 assets")')
        paths=page.evaluate('layer.getLayers().map(l=>({type:l.feature.geometry.type,color:l.options.color,fill:l.options.fillColor,popup:!!l.getPopup()}))')
        assert len(paths)==2 and all(x['type']=='Polygon' and x['fill']=='#57b8c5' and x['popup'] for x in paths)
        assert {x['color'] for x in paths}=={'#2a9d4a','#d62828'}
        page.evaluate('map.fitBounds(layer.getBounds().pad(.6), {animate:false})')
        page.evaluate('layer.getLayers().find(l=>l.feature.properties.asset_id==="T-clean").openPopup()')
        page.wait_for_timeout(300)
        page.screenshot(path=str(SHOTS/'tank-map-red-green.png'),full_page=True)
        page.select_option('#f_flag','true');page.wait_for_function('document.getElementById("summary").textContent.startsWith("1 assets")')
        assert not errors,errors
        browser.close()
        print('PASS: offline field reload, map taps/closure, IndexedDB polygon persistence/reload/sync, GPS point/pipeline regression, tank filters/counts, red/green filled polygons and popups.')
        print('Screenshots:',SHOTS)
finally:
    server.terminate();server.wait(timeout=10)
