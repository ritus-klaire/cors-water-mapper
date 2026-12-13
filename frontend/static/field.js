'use strict';
const $ = id => document.getElementById(id);
let fixes = [];   // stored positions: one point summary, or one summary per pipeline vertex
let installPrompt;
let corners = [], polygonClosed = false, tankMap = null, cornerLayer = null;
const polygonMode = () => $('asset_type').value === 'tank' && $('tank_geometry').value === 'polygon';
const gpsPathMode = () => $('asset_type').value === 'pipeline';
let tileLayer = null, watchId = null, gpsGeneration = 0;
// Repeated phone readings: a point is 60 s of fixes, each pipeline vertex 20 s.
// scripts/smoke_*.py shorten these through window.CORS_CAPTURE_SECONDS; the field UI has no shorter option.
const CAPTURE_SECONDS = Object.assign({point: 60, vertex: 20}, window.CORS_CAPTURE_SECONDS || {});
const MIN_READINGS = 10;   // fewer readings than this is kept but called out as thin
// Survey method. The recorder offers only the three positioning methods a field team records with.
// digitized_from_map, open_source_dataset, dgps and cors_rtk stay valid stored values for the viewer and
// for imports, but are not choices here. Map taps are always digitized_from_map, set automatically.
let methodChoice = 'handheld_gps';
const methodValue = () => polygonMode() ? 'digitized_from_map' : $('survey_method').value;
function syncSourceNote() {
  const m = methodValue();
  const show = m === 'digitized_from_map' || m === 'open_source_dataset';
  $('source-note-label').hidden = !show;
  if (!show) $('source_note').value = '';
}
function syncMethod() {
  const sel = $('survey_method'), locked = polygonMode();
  $('method-select-label').hidden = locked;
  $('method-locked').hidden = !locked;
  if (!locked) sel.value = methodChoice;
  syncSourceNote();
}
let session = null;
function stopRecording() {
  gpsGeneration++;
  if (watchId !== null) navigator.geolocation.clearWatch(watchId);
  watchId = null;
  $('record-perimeter').disabled = false; $('pause-perimeter').disabled = true;
  if (!session) $('capture').disabled = false;
}
function accuracyBand(m) {
  if (m === null || m === undefined || !Number.isFinite(m)) return 'unknown';
  return m <= 5 ? 'green' : m <= 15 ? 'amber' : 'red';
}
function showReadings(readings) {
  const list = readings || (session ? session.readings : []);
  $('readings').replaceChildren();
  $('reading-count').textContent = list.length;
  $('readings-label').hidden = !list.length;
  list.forEach((f, i) => {
    const li = document.createElement('li');
    li.textContent = `${i+1}. ${f.lat.toFixed(6)}, ${f.lon.toFixed(6)} | +/- ${f.accuracy.toFixed(1)} m | ${new Date(f.timestamp).toLocaleTimeString()}`;
    li.className = 'band-' + accuracyBand(f.accuracy);
    $('readings').append(li);
  });
}
function showFixes() {
  $('vertices').replaceChildren();
  fixes.forEach((f, i) => {
    const parts = [`${i+1}. ${f.lat.toFixed(6)}, ${f.lon.toFixed(6)}`, 'phone GPS reading'];
    if (Number.isInteger(f.n)) parts.push(`${f.n} readings over ${f.seconds || '?'} s`);
    if (typeof f.spread_m === 'number') parts.push(`spread ${f.spread_m.toFixed(1)} m`);
    parts.push(`+/- ${f.accuracy.toFixed(1)} m`);
    const li = document.createElement('li');
    li.textContent = parts.join(' | ');
    li.className = 'band-' + accuracyBand(f.accuracy);
    $('vertices').append(li);
  });
}
function addReading(position) {
  if (!session) return;
  const c = position.coords, now = Date.now();
  const fix = {lat: c.latitude, lon: c.longitude, accuracy: c.accuracy, timestamp: position.timestamp};
  if (![fix.lat, fix.lon, fix.accuracy].every(Number.isFinite) || fix.accuracy < 0) {
    $('gps-status').textContent = 'Ignored one invalid GPS reading (bad coordinate or accuracy). It is not counted.'; return;
  }
  if (!Number.isFinite(fix.timestamp) || now - fix.timestamp > 30000 || fix.timestamp > now + 5000) {
    $('gps-status').textContent = 'Ignored one stale GPS reading. Waiting for a fresh fix.'; return;
  }
  session.readings.push(fix);
  $('capture-count').textContent = session.readings.length;
  showReadings();
}
function startSession(kind) {
  if (session || !gpsAvailable()) return;
  const seconds = CAPTURE_SECONDS[kind];
  session = {kind, seconds, readings: [], endsAt: Date.now() + seconds * 1000, watchId: null, ticker: null};
  $('capture').disabled = true; $('cancel-capture').hidden = false; $('record-perimeter').disabled = true;
  $('capture-status').hidden = false; $('capture-count').textContent = '0'; $('capture-left').textContent = String(seconds);
  showReadings([]);
  $('gps-status').textContent = `Capturing for ${seconds} s. Keep the phone still and this page visible. Every reading is kept.`;
  session.watchId = navigator.geolocation.watchPosition(addReading, gpsError, {enableHighAccuracy: true, timeout: 20000, maximumAge: 0});
  session.ticker = setInterval(() => {
    if (!session) return;
    const left = Math.max(0, Math.ceil((session.endsAt - Date.now()) / 1000));
    $('capture-left').textContent = String(left);
    if (left <= 0) finishSession();
  }, 250);
}
function endSession() {
  const s = session; session = null;
  if (!s) return null;
  if (s.watchId !== null) navigator.geolocation.clearWatch(s.watchId);
  if (s.ticker) clearInterval(s.ticker);
  $('capture-status').hidden = true; $('cancel-capture').hidden = true;
  $('capture').disabled = false; $('record-perimeter').disabled = polygonClosed;
  return s;
}
function cancelSession(message) {
  if (!session) return;
  endSession(); showReadings([]);
  if (message) $('gps-status').textContent = message;
}
function finishSession() {
  if (!session) return;
  const s = endSession();
  let summary;
  try { summary = TankGeometry.summarizeReadings(s.readings, MIN_READINGS); }
  catch (error) { showReadings(s.readings); $('gps-status').textContent = error.message + ' Nothing was stored; capture again.'; return; }
  summary.seconds = s.seconds;
  showReadings([]);
  let warning = '';
  if (s.kind === 'point') { fixes = [summary]; showFixes(); }
  else {
    if (polygonClosed) { $('gps-status').textContent = 'Polygon closed. Undo or clear before recording more vertices.'; return; }
    const previous = fixes[fixes.length - 1];
    if (previous && TankGeometry.distance(previous, summary) <= Math.max(3, previous.accuracy + summary.accuracy))
      warning = ` Vertex ${fixes.length + 1} is within the jitter distance of vertex ${fixes.length}; move further before the next one.`;
    fixes.push(summary); drawPolygon();
  }
  if (summary.low_count) warning += ` Only ${summary.n} readings arrived, fewer than the usual ${MIN_READINGS}; treat this position with caution.`;
  $('gps-status').textContent = `Stored ${summary.n} readings over ${summary.seconds} s. Spread ${summary.spread_m.toFixed(1)} m, accuracy +/- ${summary.accuracy.toFixed(1)} m (the larger of the device median and twice the spread).${warning}`;
}
function drawPolygon() {
  const walking = gpsPathMode();
  const points = walking ? fixes.map(f=>[f.lon,f.lat]) : corners;
  if (walking) showFixes();
  else {
    $('vertices').replaceChildren();
    corners.forEach((c,i) => { const li=document.createElement('li'); li.textContent=`${i+1}. ${c[1].toFixed(6)}, ${c[0].toFixed(6)} | map-tapped corner`; $('vertices').append(li); });
  }
  if (tankMap) {
    cornerLayer.clearLayers();
    const latlngs = points.map(c => [c[1], c[0]]);
    latlngs.forEach((ll,i)=>L.circleMarker(ll,{radius:6,color:'#236b59'}).bindTooltip(String(i+1),{permanent:true}).addTo(cornerLayer));
    if (polygonClosed) L.polygon(latlngs,{color:'#236b59',fillColor:'#57b8c5',fillOpacity:.35}).addTo(cornerLayer);
    else if (latlngs.length>1) L.polyline(latlngs,{color:'#236b59'}).addTo(cornerLayer);
    if (walking && points.length) tankMap.fitBounds(latlngs,{maxZoom:19,padding:[24,24]});
  }
  $('record-perimeter').disabled = polygonClosed;
  $('capture').disabled = polygonClosed || !!session;
  $('save').textContent = walking ? (polygonClosed ? 'Save closed water area (tank)' : 'Save as-is (pipeline)') : 'Save asset to local queue';
  $('polygon-status').textContent = polygonClosed ? `Closed polygon: ${points.length} points. Ready to save as tank area.` :
    `${points.length} points. ${walking ? 'Save as-is for a pipeline, or Close polygon for a water area.' : 'Tap corners in boundary order, then close.'}`;
}
function resetLocation() {
  cancelSession('');
  stopRecording(); fixes = []; corners = []; polygonClosed = false;
  showReadings([]); showFixes(); if (polygonMode() || gpsPathMode()) drawPolygon(); else if (cornerLayer) cornerLayer.clearLayers();
}
function captureMode() {
  $('tank-mode').hidden = $('asset_type').value !== 'tank';
  const area = polygonMode() || gpsPathMode(), walking = gpsPathMode();
  $('polygon-controls').hidden = !area;
  $('walk-controls').hidden = !walking; $('tap-hint').hidden = walking;
  $('center-map').hidden = walking;
  $('capture').hidden = area && !walking; $('gps-status').hidden = area && !walking;
  $('capture').textContent = walking ? 'Capture GPS vertex (20 s)' : 'Capture GPS position (60 s)';
  syncMethod();
  if (area && !tankMap && window.L) {
    tankMap = L.map('tank-map').setView([13.6,79.403],18);
    cornerLayer = L.layerGroup().addTo(tankMap);
    tankMap.on('click',e=>{
      if (gpsPathMode()) return;
      if (polygonClosed) { $('polygon-status').textContent='Polygon closed. Undo or clear before changing corners.'; return; }
      corners.push([e.latlng.lng,e.latlng.lat]); drawPolygon();
    });
  }
  if (tankMap) {
    if (tileLayer) { tankMap.removeLayer(tileLayer); tileLayer=null; }
    // GPS mode uses only a blank coordinate grid. Never request tiles in this mode.
    if (area && !walking) tileLayer=L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'&copy; OpenStreetMap contributors'}).addTo(tankMap);
    if (area) setTimeout(()=>tankMap.invalidateSize(),0);
  }
  if (!area) $('save').textContent='Save asset to local queue';
  if (area) {
    drawPolygon();
    if (!window.L && !walking) $('polygon-status').textContent='Map library unavailable. Reopen online or choose GPS perimeter mode.';
  }
}
$('tank_geometry').addEventListener('change',()=>{resetLocation();captureMode();});
$('close-polygon').addEventListener('click',()=>{
  stopRecording();
  try { if(gpsPathMode()) TankGeometry.polygonFromGps(fixes); else TankGeometry.closeRing(corners); polygonClosed=true; drawPolygon(); }
  catch(e) { $('polygon-status').textContent=e.message; }
});
$('undo-corner').addEventListener('click',()=>{
  stopRecording(); polygonClosed=false;
  if(gpsPathMode()) fixes.pop(); else corners.pop(); drawPolygon();
});
$('center-map').addEventListener('click',()=>{
  if(!tankMap || !navigator.geolocation || !isSecureContext) { $('polygon-status').textContent='GPS centering needs HTTPS and location permission.';return; }
  const generation=gpsGeneration;
  navigator.geolocation.getCurrentPosition(p=>{
    if(generation!==gpsGeneration || gpsPathMode() || !polygonMode()) return;
    tankMap.setView([p.coords.latitude,p.coords.longitude],19);
    $('polygon-status').textContent='Map centered. Tap corners. GPS accuracy is not assigned to tapped corners.';
  },()=>{ if(generation===gpsGeneration) $('polygon-status').textContent='Could not get GPS location. Pan to the tank.'; },{enableHighAccuracy:true,timeout:20000,maximumAge:0});
});
function gpsAvailable() {
  if(!isSecureContext) { $('gps-status').textContent='GPS requires HTTPS (or localhost).';return false; }
  if(!navigator.geolocation) { $('gps-status').textContent='Location capture is unavailable in this browser.';return false; }
  if(gpsPathMode() && polygonClosed) { $('gps-status').textContent='Polygon closed. Undo or clear before recording more.';return false; }
  return true;
}
function recordFix(position) {
  const c=position.coords, fix={lat:c.latitude,lon:c.longitude,accuracy:c.accuracy,timestamp:position.timestamp};
  if(!Number.isFinite(fix.timestamp) || Date.now()-fix.timestamp>30000 || fix.timestamp>Date.now()+5000) { $('gps-status').textContent='Stale or invalid GPS timestamp. Waiting for a fresh fix.';return; }
  try {
    TankGeometry.acceptGpsFix([],fix);
    if(gpsPathMode()) {
      const accepted=TankGeometry.acceptGpsFix(fixes,fix);
      if(!accepted.accepted) { $('gps-status').textContent=accepted.nearIndex===0 && fixes.length>=3 ? 'Near the first point. Pause and use Close polygon; no duplicate endpoint added.' : 'Nearby GPS fix skipped to reduce jitter. Keep walking or wait for better accuracy.';return; }
      fixes.push(fix); drawPolygon();
    } else { fixes=$('asset_type').value==='pipeline' ? [...fixes,fix] : [fix];showFixes(); }
    $('gps-status').textContent=`GPS point recorded (+/- ${fix.accuracy.toFixed(1)} m). ${fix.accuracy>10 ? 'Above the 10 m QA threshold; it will be flagged low_accuracy.' : 'Device-reported accuracy only.'}`;
  } catch(e) { $('gps-status').textContent=e.message; }
}
function gpsError(error) {
  stopRecording();
  if (session) endSession();
  $('gps-status').textContent=({1:'Location permission denied. Enable it in browser settings.',2:'Position unavailable. Move outdoors and try again.',3:'GPS timed out. Try again.'})[error.code] || error.message;
}
$('record-perimeter').addEventListener('click',()=>{
  if(!gpsPathMode() || !gpsAvailable() || watchId!==null || session) return;
  const generation=++gpsGeneration;
  $('record-perimeter').disabled=true; $('pause-perimeter').disabled=false; $('capture').disabled=true;
  $('gps-status').textContent='Recording perimeter. Keep this page visible while walking.';
  watchId=navigator.geolocation.watchPosition(p=>{if(generation===gpsGeneration) recordFix(p);},e=>{if(generation===gpsGeneration) gpsError(e);},{enableHighAccuracy:true,timeout:20000,maximumAge:0});
});
$('pause-perimeter').addEventListener('click',()=>{stopRecording();$('gps-status').textContent='Paused. Check the points, undo, continue recording or close.';});
document.addEventListener('visibilitychange',()=>{if(document.hidden && watchId!==null) { stopRecording();$('gps-status').textContent='Recording paused while the page was hidden. Resume before walking further.'; }});
window.addEventListener('pagehide',()=>{stopRecording();cancelSession('');});
const status = (text, error = false) => { $('status').textContent = text; $('status').classList.toggle('error', error); };
async function send(feature) {
  let response;
  try {
    response = await fetch('/ingest/geojson', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({type:'FeatureCollection', features:[feature]}), signal:AbortSignal.timeout(75000)});
  } catch (cause) { const e = new Error('Network unavailable or upload timed out. Kept locally for retry.'); e.network = true; throw e; }
  if (response.status === 401) { const e = new Error('Login needed'); e.auth = true; throw e; }
  if (!response.ok) throw new Error('Server ' + response.status + ': ' + (await response.text()).slice(0, 300));
  const result = await response.json();
  if (result.assets_ingested !== 1) throw new Error('Server did not confirm this asset. Kept for retry.');
}
const outbox = new CorsQueue.Outbox(CorsQueue.indexedStore(), send);
function connection() {
  $('connection').textContent = navigator.onLine ? 'Online' : 'Offline - saving locally';
  $('connection').classList.toggle('offline', !navigator.onLine);
}
async function refresh() {
  const rows = await outbox.store.all();
  $('count').textContent = rows.length;
  $('pending').replaceChildren();
  for (const row of rows) {
    const li = document.createElement('li');
    li.textContent = `${row.feature.properties.asset_type} | ${row.id} | ${(row.feature.properties.accuracy_m == null ? 'accuracy unknown' : row.feature.properties.accuracy_m.toFixed(1) + ' m')}` + (row.error ? ` | Needs retry: ${row.error}` : ' | Waiting for sync');
    $('pending').append(li);
  }
}
async function sync(retried = false) {
  if (!navigator.onLine) { status('Offline. Records remain on this device.'); await refresh(); return; }
  $('sync').disabled = true;
  try { const sent = await outbox.sync(); await refresh(); const pending = await outbox.store.all(); status(`${sent} asset(s) synced. ${pending.length} pending.`);
    if (outbox.authNeeded) {
      outbox.authNeeded = false; status(`Login needed. ${pending.length} record(s) are safe on this device.`, true);
      if (!retried) { $('sync').disabled = false; await CorsAuth.prompt(); return sync(true); }
    } }
  catch (error) { status('Local storage error: ' + error.message + '. Export a backup if available.', true); }
  finally { $('sync').disabled = false; }
}
$('asset_type').addEventListener('change', () => { resetLocation(); captureMode(); $('gps-status').textContent = 'Asset type changed. Capture a new position.'; });
$('survey_method').addEventListener('change', () => { if ($('survey_method').disabled) return; methodChoice = $('survey_method').value; syncSourceNote(); });
$('clear-location').addEventListener('click', () => { resetLocation(); $('gps-status').textContent = 'Positions cleared.'; });
$('capture').addEventListener('click',()=>{
  if(session) return;
  if(!gpsAvailable() || (polygonMode() && !gpsPathMode())) return;
  startSession(gpsPathMode() ? 'vertex' : 'point');
});
$('cancel-capture').addEventListener('click',()=>cancelSession('Capture cancelled. No readings stored.'));
$('record-form').addEventListener('submit', async event => {
  event.preventDefault();
  const walking = gpsPathMode();
  const area = walking ? polygonClosed : polygonMode();
  const pipeline = walking && !polygonClosed;
  let ring, gpsPolygon;
  if (area) {
    if (!polygonClosed) { status('Close the tank polygon before saving.', true); return; }
    try { if(walking) { gpsPolygon=TankGeometry.polygonFromGps(fixes); ring=gpsPolygon.geometry.coordinates[0]; } else ring=TankGeometry.closeRing(corners); } catch (e) { status(e.message, true); return; }
  }
  if (!area && fixes.length < (pipeline ? 2 : 1)) { status(pipeline ? 'Capture at least two pipeline vertices.' : 'Capture a GPS position first.', true); return; }
  if ((!area || walking) && Date.now() - fixes[fixes.length-1].timestamp > 300000) { status('Last GPS fix is over five minutes old. Capture another position before saving.', true); return; }
  if (pipeline && new Set(fixes.map(f => f.lon + ',' + f.lat)).size < 2) { status('A pipeline needs two distinct positions.', true); return; }
  stopRecording();
  $('save').disabled = true;
  try {
    const timestamp = area && !walking ? Date.now() : fixes[0].timestamp;
    const d = new Date(timestamp);
    const day = `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
    const asset_id = 'F-' + crypto.randomUUID();
    const optional = id => $(id).value.trim() || null;
    // Summary only: the readings themselves stay on this screen and are never uploaded.
    const summaries = (area && !walking) ? [] : fixes.filter(f => Number.isInteger(f.n));
    const n_readings = summaries.length ? Math.min(...summaries.map(f => f.n)) : null;
    const spreads = summaries.map(f => f.spread_m).filter(v => typeof v === 'number');
    const spread_m = spreads.length ? Math.max(...spreads) : null;
    const feature = {type:'Feature',id:asset_id,geometry:area?{type:'Polygon',coordinates:[ring]}:{type:pipeline?'LineString':'Point',coordinates:pipeline?fixes.map(f=>[f.lon,f.lat]):[fixes[0].lon,fixes[0].lat]},properties:{asset_id,asset_type:walking ? (area?'tank':'pipeline') : $('asset_type').value,survey_method:methodValue(),source_note:optional('source_note'),accuracy_m:walking && area?gpsPolygon.accuracy_m:area?null:fixes.reduce((m,f)=>Math.max(m,f.accuracy),0),n_readings,spread_m,surveyed_at:day,surveyed_by:optional('surveyed_by'),material:optional('material'),diameter_mm:optional('diameter_mm')?Number($('diameter_mm').value):null,install_year:optional('install_year')?Number($('install_year').value):null,condition:optional('condition'),notes:optional('notes')}};
    await outbox.enqueue(feature);
    resetLocation(); $('gps-status').textContent = 'Saved. Capture the next asset.';
    for (const id of ['material','diameter_mm','install_year','condition','notes','source_note']) $(id).value = '';
    status('Saved locally as ' + asset_id + '.'); await refresh();
    if (navigator.onLine) await sync();
  } catch (error) { status('Save failed: ' + error.message + '. Do not leave this page until you retry.', true); }
  finally { $('save').disabled = false; }
});
$('sync').addEventListener('click', () => sync());
$('export').addEventListener('click', async () => {
  try {
    const rows = await outbox.store.all();
    const url = URL.createObjectURL(new Blob([JSON.stringify({type:'FeatureCollection',features:rows.map(row=>row.feature)},null,2)],{type:'application/geo+json'}));
    const a = document.createElement('a'); a.href=url; a.download='cors-pending-'+new Date().toISOString().slice(0,10)+'.geojson'; a.click(); setTimeout(()=>URL.revokeObjectURL(url),10000);
  } catch(error) { status('Export failed: ' + error.message, true); }
});
window.addEventListener('online', () => {connection(); sync();});
window.sync = sync;
window.finishCapture = finishSession;   // test hook for scripts/smoke_*.py; not used by the field UI
window.addEventListener('offline', connection);
window.addEventListener('beforeinstallprompt', event => {event.preventDefault();installPrompt=event;$('install').hidden=false;});
$('install').addEventListener('click', async () => { if(installPrompt){await installPrompt.prompt();installPrompt=null;$('install').hidden=true;} });
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(error=>status('Offline shell unavailable: '+error.message,true));
captureMode(); connection(); CorsAuth.me().then(u => { if (u === null) return CorsAuth.prompt('Log in before you go into the field. Records saved on this device are kept.'); }).then(() => refresh()).then(() => sync()).catch(error=>status('Local storage unavailable: '+error.message,true));
