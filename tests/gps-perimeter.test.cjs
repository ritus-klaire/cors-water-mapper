const test=require('node:test'),assert=require('node:assert/strict');
const {polygonFromGps,acceptGpsFix}=require('../frontend/static/tank-geometry.js');
const fix=(lon,lat,accuracy=1)=>({lon,lat,accuracy,timestamp:Date.now()});
const good=[fix(79.4,13.6,1),fix(79.4002,13.6,2),fix(79.4002,13.6002,3),fix(79.4,13.6002,4)];
test('GPS ring closes without mutating fixes and preserves worst accuracy',()=>{
 const copy=JSON.stringify(good),r=polygonFromGps(good);
 assert.equal(r.geometry.type,'Polygon');assert.equal(r.geometry.coordinates[0].length,5);
 assert.deepEqual(r.geometry.coordinates[0][0],r.geometry.coordinates[0][4]);
 assert.equal(r.accuracy_m,4);assert.equal(JSON.stringify(good),copy);
});
test('same-spot jitter, accuracy overlap and exact duplicates are not new vertices',()=>{
 assert.equal(acceptGpsFix([good[0]],fix(79.400001,13.600001)).accepted,false);
 assert.equal(acceptGpsFix([good[0]],fix(79.40005,13.6,10)).accepted,false);
 assert.equal(acceptGpsFix([good[0]],good[0]).accepted,false);
 assert.equal(acceptGpsFix([good[0]],good[1]).accepted,true);
});
test('return to first vertex is skipped and close adds exact endpoint',()=>{
 assert.deepEqual(acceptGpsFix(good,fix(79.400001,13.600001)),{accepted:false,nearIndex:0});
 assert.deepEqual(polygonFromGps(good).geometry.coordinates[0][4],[79.4,13.6]);
});
test('reject fewer than three separated fixes, jitter-only triangle and collinear path',()=>{
 for(const points of [[],good.slice(0,2),[fix(0,0),fix(.000001,0),fix(0,.000001)],
 [fix(0,0),fix(.001,.001),fix(.002,.002)]]) assert.throws(()=>polygonFromGps(points));
});
test('reject crossed or self-touching GPS path',()=>{
 assert.throws(()=>polygonFromGps([good[0],good[2],good[3],good[1]]),/crosses/);
 assert.throws(()=>polygonFromGps([fix(0,0),fix(.002,0),fix(.002,.002),fix(.001,0),fix(0,.002)]),/touches/);
});
test('invalid device coordinate/accuracy is rejected, not assigned unknown accuracy',()=>{
 for(const f of [fix(181,0),fix(0,91),fix(NaN,0),fix(0,0,NaN),fix(0,0,-1),fix(0,0,Infinity)]) {
  assert.throws(()=>acceptGpsFix([],f));assert.throws(()=>polygonFromGps([good[0],good[1],f]));
 }
});
test('three well-separated vertices suffice; zero accuracy still gets 3m jitter floor',()=>{
 assert.equal(polygonFromGps(good.slice(0,3)).accuracy_m,3);
 assert.equal(acceptGpsFix([fix(0,0,0)],fix(.000001,0,0)).accepted,false);
});
const {Outbox}=require('../frontend/static/queue.js');
test('GPS polygon survives offline retry and a fresh Outbox, then uploads exact feature',async()=>{
 const rows=new Map(),store={put:async r=>rows.set(r.id,structuredClone(r)),all:async()=>[...rows.values()].map(r=>structuredClone(r)),remove:async id=>rows.delete(id)};
 const p=polygonFromGps(good),f={type:'Feature',geometry:p.geometry,properties:{asset_id:'GPS-area',asset_type:'tank',survey_method:'handheld_gps',accuracy_m:p.accuracy_m}};
 let sent;
 const offline=new Outbox(store,async()=>{const e=new Error('offline');e.network=true;throw e;});
 await offline.enqueue(f);assert.equal(await offline.sync(),0);
 const restarted=new Outbox(store,async feature=>{sent=feature;});
 assert.deepEqual((await store.all())[0].feature,f);assert.equal(await restarted.sync(),1);assert.deepEqual(sent,f);assert.equal(rows.size,0);
});
test('auth expiry keeps GPS polygon, counts no failed attempt, then retries after login',async()=>{
 const rows=new Map(),store={put:async r=>rows.set(r.id,structuredClone(r)),all:async()=>[...rows.values()].map(r=>structuredClone(r)),remove:async id=>rows.delete(id)};
 let login=false;const b=new Outbox(store,async()=>{if(!login){const e=new Error('login');e.auth=true;throw e;}});
 const p=polygonFromGps(good);await b.enqueue({type:'Feature',geometry:p.geometry,properties:{asset_id:'GPS-auth',asset_type:'tank',survey_method:'handheld_gps',accuracy_m:p.accuracy_m}});
 assert.equal(await b.sync(),0);assert.equal(b.authNeeded,true);assert.equal((await store.all())[0].attempts,0);
 login=true;b.authNeeded=false;assert.equal(await b.sync(),1);assert.equal(rows.size,0);
});
