"""Local-only browser smoke. Real field UI, IndexedDB, auth client and importer.
Default uses a small disposable HTTP API fixture. Add --real-api to test the full
FastAPI/auth server in memory. No external database is used in either mode.
Mocks GPS fixes and simulates auth expiry. No external DB/site is contacted.
Requires playwright, shapely and local Chrome. Real phone GPS is not tested.
"""
import json, os, threading, time, sys, subprocess, socket
REAL_API = "--real-api" in sys.argv
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright
from backend.app.ingest import parse_geojson
ROOT=Path(__file__).resolve().parents[1]
SHOTS=ROOT/'test-artifacts';SHOTS.mkdir(exist_ok=True)
class Handler(SimpleHTTPRequestHandler):
    logged_in=True
    assets={}
    def __init__(self,*args,**kwargs):super().__init__(*args,directory=str(ROOT/'frontend'),**kwargs)
    def log_message(self,*args):pass
    def answer(self,code,obj):
        self.send_response(code);self.send_header('Content-Type','application/json');self.end_headers();self.wfile.write(json.dumps(obj).encode())
    def do_GET(self):
        if self.path=='/auth/me':return self.answer(200 if Handler.logged_in else 401,{'username':'test','role':'collector'})
        if self.path=='/field':self.path='/field.html'
        if self.path=='/manifest.webmanifest':return self.answer(200,{'name':'Local test','start_url':'/field','display':'standalone'})
        if self.path.startswith('/static/icons/'):
            self.send_response(200);self.send_header('Content-Type','image/png');self.end_headers();self.wfile.write(bytes.fromhex('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082'));return
        try:return super().do_GET()
        except (BrokenPipeError,ConnectionResetError):return
    def do_POST(self):
        data=json.loads(self.rfile.read(int(self.headers.get('Content-Length','0'))))
        if self.path=='/auth/login':Handler.logged_in=True;return self.answer(200,{'username':'test','role':'collector'})
        if self.path!='/ingest/geojson':return self.answer(404,{})
        if not Handler.logged_in:return self.answer(401,{'detail':'Login needed'})
        try:
            assets,_=parse_geojson(data)
            for asset in assets:Handler.assets[asset['asset_id']]=asset
            return self.answer(200,{'assets_ingested':len(assets)})
        except ValueError as e:return self.answer(422,{'detail':str(e)})
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
BASE=f'http://127.0.0.1:{server.server_port}'
if REAL_API:
    port=server.server_port;server.server_close()
    env={**os.environ,'STORE':'memory','AUTH_SECRET':'local-browser-test-secret-0123456789012345','ADMIN_USERNAME':'test','ADMIN_PASSWORD':'local-test-password-1','COOKIE_SECURE':'0'}
    process=subprocess.Popen([sys.executable,'-m','uvicorn','backend.app.main:app','--host','127.0.0.1','--port',str(port)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
else:
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
GPS="""() => {
 let next=1;window.gpsWatch=null;window.gpsPending=null;
 navigator.geolocation.watchPosition=(ok,fail)=>{window.gpsWatch=ok;return next++;};
 navigator.geolocation.clearWatch=()=>{window.gpsWatch=null;};
 navigator.geolocation.getCurrentPosition=(ok,fail)=>{window.gpsPending=ok;};
 window.emitFix=(lon,lat,accuracy=1)=>{
   const fn=window.gpsWatch||window.gpsPending;window.gpsPending=null;
   if(fn)fn({coords:{longitude:lon,latitude:lat,accuracy},timestamp:Date.now()});
 };
}"""
try:
 with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('CHROME_PATH','/usr/bin/google-chrome'),headless=True,args=['--no-sandbox'])
    ctx=browser.new_context(viewport={'width':390,'height':844});ctx.add_init_script("("+GPS+")()")
    ctx.add_init_script("window.CORS_CAPTURE_SECONDS={point:1,vertex:1}")
    tile_requests=[];ctx.route('https://tile.openstreetmap.org/**',lambda r:(tile_requests.append(r.request.url),r.abort()))
    page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    if REAL_API:
        for _ in range(100):
            try:
                ctx.request.get(BASE+'/health');break
            except Exception:time.sleep(.1)
        assert ctx.request.post(BASE+'/auth/login',data={'username':'test','password':'local-test-password-1'}).status==200
    page.goto(BASE+'/field');page.evaluate('navigator.serviceWorker.ready');page.wait_for_function('navigator.serviceWorker.controller!==null')
    ctx.set_offline(True);page.reload();page.wait_for_function('typeof CorsQueue!=="undefined"')
    page.select_option('#asset_type','pipeline');page.fill('#surveyed_by','Synthetic GPS test')
    assert 'Save as-is (pipeline)' in page.inner_text('#save')
    page.click('#record-perimeter')
    points=[[79.4,13.6,1],[79.4002,13.6,2],[79.4002,13.6002,3],[79.4,13.6002,4]]
    for f in points:page.evaluate('(f)=>emitFix(...f)',f)
    page.evaluate('emitFix(79.400001,13.600001,1)')
    assert page.evaluate('fixes.length')==4
    page.click('#pause-perimeter');page.click('#close-polygon')
    assert 'Closed polygon: 4 points' in page.inner_text('#polygon-status')
    assert 'Save closed water area (tank)' in page.inner_text('#save')
    assert '+/- 4.0 m' in page.inner_text('#vertices')
    assert tile_requests==[],tile_requests
    page.locator('#polygon-controls').scroll_into_view_if_needed();page.screenshot(path=str(SHOTS/'gps-closed-mobile.png'),full_page=True)
    page.screenshot(path=str(SHOTS/'gps-controls-mobile.png'))
    page.click('#save');page.wait_for_function('document.getElementById("count").textContent==="1"')
    feature=page.evaluate('outbox.store.all()')[0]['feature']
    assert feature['properties']['asset_type']=='tank' and feature['properties']['accuracy_m']==4
    assert feature['properties']['survey_method']=='handheld_gps'
    ring=feature['geometry']['coordinates'][0];assert len(ring)==5 and ring[0]==ring[-1]
    page.reload();page.wait_for_function('document.getElementById("count").textContent==="1"')
    assert page.evaluate('outbox.store.all()')[0]['feature']==feature
    page.screenshot(path=str(SHOTS/'gps-offline-queue.png'),full_page=True)
    # Open path must save as pipeline, no Close action required.
    page.select_option('#asset_type','pipeline');page.fill('#surveyed_by','Synthetic GPS test');page.click('#record-perimeter')
    for f in points[:2]:page.evaluate('(f)=>emitFix(...f)',f)
    page.click('#save');page.wait_for_function('document.getElementById("count").textContent==="2"')
    rows=page.evaluate('outbox.store.all()');pipeline=next(r['feature'] for r in rows if r['feature']['properties']['asset_type']=='pipeline')
    assert pipeline['geometry']['type']=='LineString' and pipeline['properties']['accuracy_m']==2
    # Simulated expired server session: real client must retain queue and ask login.
    if REAL_API:ctx.request.post(BASE+'/auth/logout')
    Handler.logged_in=False;ctx.set_offline(False);page.wait_for_selector('#login-overlay')
    rows=page.evaluate('outbox.store.all()');assert len(rows)==2 and all(r['attempts']==0 for r in rows)
    page.fill('#login-user','test');page.fill('#login-pass','local-test-password-1' if REAL_API else 'fixture-only');page.click('#login-submit')
    page.wait_for_function('document.getElementById("count").textContent==="0"')
    if REAL_API:
        assets=ctx.request.get(BASE+'/assets').json()['features'];assert len(assets)==2
        assert next(a for a in assets if a['id']==feature['properties']['asset_id'])['geometry']==feature['geometry']
    else:assert len(Handler.assets)==2 and Handler.assets[feature['properties']['asset_id']]['geometry']==feature['geometry']
    # Undo really removes a vertex after closure; stale callback cannot add after clear.
    page.click('#record-perimeter')
    for f in points:page.evaluate('(f)=>emitFix(...f)',f)
    page.click('#close-polygon');page.click('#undo-corner');assert page.evaluate('fixes.length')==3
    assert not page.evaluate('polygonClosed');page.click('#clear-location');assert page.evaluate('fixes.length')==0
    page.click('#capture');page.evaluate('() => {window.staleCallback=gpsWatch;}');page.click('#clear-location')
    page.evaluate('staleCallback({coords:{longitude:79.4,latitude:13.6,accuracy:1},timestamp:Date.now()})');assert page.evaluate('fixes.length')==0
    # Reject a crossing boundary without silently saving an open pipeline as a closed area.
    page.click('#record-perimeter')
    for f in [points[0],points[2],points[3],points[1]]:page.evaluate('(f)=>emitFix(...f)',f)
    page.click('#close-polygon');assert 'crosses' in page.inner_text('#polygon-status');assert not page.evaluate('polygonClosed')
    page.click('#clear-location')
    # Point capture is a repeated-reading session: every fix counts, the median is stored.
    page.select_option('#asset_type','valve');page.click('#capture')
    assert page.evaluate('document.getElementById("capture-status").hidden') is False
    for f in [points[0],[79.40004,13.60002,3],[79.39996,13.59998,4],[79.40001,13.60001,2]]:page.evaluate('(f)=>emitFix(...f)',f)
    assert page.evaluate('document.getElementById("capture-count").textContent')=='4'
    page.wait_for_function('fixes.length === 1')
    summary=page.evaluate('fixes[0]')
    assert summary['n']==4 and summary['spread_m']>0
    assert abs(summary['accuracy']-max(summary['device_accuracy'],2*summary['spread_m']))<1e-9
    assert 'phone GPS reading' in page.inner_text('#vertices')
    page.click('#save');page.wait_for_function('document.getElementById("count").textContent==="0"')
    # Separate tap-corners fallback remains digitized, unknown accuracy.
    page.select_option('#asset_type','tank');page.select_option('#tank_geometry','polygon')
    page.locator('#tank-map').scroll_into_view_if_needed();box=page.locator('#tank-map').bounding_box()
    for x,y in [(80,80),(260,80),(260,230),(80,230)]:page.mouse.click(box['x']+x,box['y']+y)
    page.click('#close-polygon');assert page.evaluate('polygonClosed')
    ctx.set_offline(True);page.click('#save');page.wait_for_function('document.getElementById("count").textContent==="1"')
    tap=page.evaluate('outbox.store.all()')[0]['feature'];assert tap['properties']['survey_method']=='digitized_from_map' and tap['properties']['accuracy_m'] is None
    # No Leaflet: GPS controls and list remain independently usable.
    fresh=browser.new_context();fresh.add_init_script("("+GPS+")()");fresh.route('**/static/vendor/leaflet.js',lambda r:r.abort())
    if REAL_API:assert fresh.request.post(BASE+'/auth/login',data={'username':'test','password':'local-test-password-1'}).status==200
    no_map=fresh.new_page();no_map.goto(BASE+'/field');no_map.select_option('#asset_type','pipeline');no_map.fill('#surveyed_by','No map test');no_map.click('#record-perimeter')
    for f in points[:3]:no_map.evaluate('(f)=>emitFix(...f)',f)
    no_map.click('#close-polygon');assert 'Closed polygon: 3 points' in no_map.inner_text('#polygon-status')
    assert no_map.locator('#vertices li').count()==3
    assert not errors,errors
    browser.close()
    print('API mode:', 'real FastAPI/auth in memory' if REAL_API else 'local fixture')
    print('PASS: zero tiles in GPS mode, offline shell reload, watched GPS/jitter, closure/worst accuracy, real IndexedDB reload, open pipeline, auth expiry/retry, undo/clear/stale callbacks, crossing rejection, point and tap fallback, GPS without Leaflet.')
finally:
    if REAL_API:process.terminate();process.wait(timeout=10)
    else:server.shutdown();server.server_close()
