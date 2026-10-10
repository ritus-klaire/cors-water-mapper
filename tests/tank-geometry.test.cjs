const test=require('node:test'), assert=require('node:assert/strict');
const {closeRing}=require('../frontend/static/tank-geometry.js');
const {Outbox}=require('../frontend/static/queue.js');
test('close appends first corner without changing input',()=>{
 const p=[[79.4,13.6],[79.401,13.6],[79.401,13.601],[79.4,13.601]],copy=JSON.stringify(p);
 const r=closeRing(p);assert.equal(r.length,5);assert.deepEqual(r[0],r[4]);assert.equal(JSON.stringify(p),copy);
});
test('reject few, repeated, collinear, crossing or non-finite corners',()=>{
 for(const p of [[[0,0],[1,1]],[[0,0],[1,0],[0,0]],[[0,0],[1,1],[2,2]],[[0,0],[1,1],[0,1],[1,0]],[[0,0],[Infinity,0],[1,1]]]) assert.throws(()=>closeRing(p));
});
test('polygon outbox preserves closed geometry through failure and retry',async()=>{
 const rows=new Map(),store={put:async r=>rows.set(r.id,structuredClone(r)),all:async()=>[...rows.values()].map(r=>structuredClone(r)),remove:async id=>rows.delete(id)};
 let online=false;const sent=[];
 const b=new Outbox(store,async f=>{if(!online){const e=new Error('offline');e.network=true;throw e;}sent.push(f);});
 const f={type:'Feature',geometry:{type:'Polygon',coordinates:[closeRing([[0,0],[1,0],[1,1]])]},properties:{asset_id:'T-1',asset_type:'tank',survey_method:'digitized_from_map',accuracy_m:null}};
 await b.enqueue(f);assert.equal(await b.sync(),0);assert.deepEqual((await store.all())[0].feature,f);
 online=true;assert.equal(await b.sync(),1);assert.deepEqual(sent,[f]);assert.equal(rows.size,0);
});
