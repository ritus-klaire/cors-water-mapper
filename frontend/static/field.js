'use strict';
const $ = id => document.getElementById(id);
let fixes = [];
let installPrompt;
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
    li.textContent = `${row.feature.properties.asset_type} | ${row.id} | ${row.feature.properties.accuracy_m.toFixed(1)} m` + (row.error ? ` | Needs retry: ${row.error}` : ' | Waiting for sync');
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
function showFixes() {
  $('vertices').replaceChildren();
  fixes.forEach((f, i) => { const li = document.createElement('li'); li.textContent = `${i+1}. ${f.lat.toFixed(6)}, ${f.lon.toFixed(6)} | +/- ${f.accuracy.toFixed(1)} m | ${new Date(f.timestamp).toLocaleTimeString()}`; $('vertices').append(li); });
}
$('asset_type').addEventListener('change', () => { fixes = []; showFixes(); $('gps-status').textContent = 'Asset type changed. Capture a new position.'; });
$('clear-location').addEventListener('click', () => { fixes = []; showFixes(); $('gps-status').textContent = 'Positions cleared.'; });
$('capture').addEventListener('click', () => {
  if (!isSecureContext) { $('gps-status').textContent = 'GPS requires HTTPS (or localhost).'; return; }
  if (!navigator.geolocation) { $('gps-status').textContent = 'Location capture is unavailable in this browser.'; return; }
  $('capture').disabled = true; $('gps-status').textContent = 'Getting a fresh GPS position...';
  navigator.geolocation.getCurrentPosition(position => {
    const c = position.coords;
    if (![c.latitude,c.longitude,c.accuracy].every(Number.isFinite) || c.accuracy < 0) { $('gps-status').textContent = 'Invalid GPS reading. Try again.'; $('capture').disabled = false; return; }
    const fix = {lat:c.latitude, lon:c.longitude, accuracy:c.accuracy, timestamp:position.timestamp};
    fixes = $('asset_type').value === 'pipeline' ? [...fixes, fix] : [fix];
    showFixes(); $('gps-status').textContent = c.accuracy > 1 ? 'Position captured. Above the 1 m QA threshold; it will be flagged.' : 'Position captured. Device-reported accuracy only.';
    $('capture').disabled = false;
  }, error => { $('gps-status').textContent = ({1:'Location permission denied. Enable it in browser settings.',2:'Position unavailable. Move outdoors and try again.',3:'GPS timed out. Try again.'})[error.code] || error.message; $('capture').disabled = false; }, {enableHighAccuracy:true, timeout:20000, maximumAge:0});
});
$('record-form').addEventListener('submit', async event => {
  event.preventDefault();
  const pipeline = $('asset_type').value === 'pipeline';
  if (fixes.length < (pipeline ? 2 : 1)) { status(pipeline ? 'Capture at least two pipeline vertices.' : 'Capture a GPS position first.', true); return; }
  if (Date.now() - fixes[fixes.length-1].timestamp > 300000) { status('Last GPS fix is over five minutes old. Capture another position before saving.', true); return; }
  if (pipeline && new Set(fixes.map(f => f.lon + ',' + f.lat)).size < 2) { status('A pipeline needs two distinct positions.', true); return; }
  $('save').disabled = true;
  try {
    const timestamp = fixes[0].timestamp;
    const d = new Date(timestamp);
    const day = `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
    const asset_id = 'F-' + crypto.randomUUID();
    const optional = id => $(id).value.trim() || null;
    const feature = {type:'Feature',id:asset_id,geometry:{type:pipeline?'LineString':'Point',coordinates:pipeline?fixes.map(f=>[f.lon,f.lat]):[fixes[0].lon,fixes[0].lat]},properties:{asset_id,asset_type:$('asset_type').value,survey_method:'handheld_gps',accuracy_m:Math.max(...fixes.map(f=>f.accuracy)),surveyed_at:day,surveyed_by:optional('surveyed_by'),material:optional('material'),diameter_mm:optional('diameter_mm')?Number($('diameter_mm').value):null,install_year:optional('install_year')?Number($('install_year').value):null,condition:optional('condition'),notes:optional('notes')}};
    await outbox.enqueue(feature);
    fixes = []; showFixes(); $('gps-status').textContent = 'Saved. Capture the next asset.';
    for (const id of ['material','diameter_mm','install_year','condition','notes']) $(id).value = '';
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
window.addEventListener('offline', connection);
window.addEventListener('beforeinstallprompt', event => {event.preventDefault();installPrompt=event;$('install').hidden=false;});
$('install').addEventListener('click', async () => { if(installPrompt){await installPrompt.prompt();installPrompt=null;$('install').hidden=true;} });
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('/sw.js').catch(error=>status('Offline shell unavailable: '+error.message,true));
connection(); CorsAuth.me().then(u => { if (u === null) return CorsAuth.prompt('Log in before you go into the field. Records saved on this device are kept.'); }).then(() => refresh()).then(() => sync()).catch(error=>status('Local storage unavailable: '+error.message,true));
