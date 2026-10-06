const {test} = require('node:test');
const assert = require('node:assert/strict');
const {Outbox} = require('../frontend/static/queue.js');
const feature = id => ({properties:{asset_id:id}});
function memory() { const rows = new Map(); return {put: async r=>rows.set(r.id,structuredClone(r)),all:async()=>[...rows.values()].map(r=>structuredClone(r)),remove:async id=>rows.delete(id)}; }
test('offline failure persists, reconstructs queue, then successful retry removes',async()=>{
 const store=memory();const box=new Outbox(store,async()=>{const e=new Error('offline');e.network=true;throw e;});
 await box.enqueue(feature('a'));await box.sync();assert.equal((await store.all()).length,1);assert.equal((await store.all())[0].attempts,1);
 const reopened=new Outbox(store,async()=>{});assert.equal(await reopened.sync(),1);assert.equal((await store.all()).length,0);
});
test('validation failure kept and later row syncs',async()=>{const store=memory();const box=new Outbox(store,async f=>{if(f.properties.asset_id==='bad')throw Error('422');});await box.enqueue(feature('bad'));await box.enqueue(feature('good'));assert.equal(await box.sync(),1);assert.deepEqual((await store.all()).map(r=>r.id),['bad']);});
test('overlapping sync calls use one sender',async()=>{let calls=0;const store=memory();const box=new Outbox(store,async()=>{calls++;await new Promise(r=>setTimeout(r,10));});await box.enqueue(feature('a'));await Promise.all([box.sync(),box.sync()]);assert.equal(calls,1);});
test('failed local write rejects save instead of claiming success',async()=>{const box=new Outbox({put:async()=>{throw Error('quota');}},async()=>{});await assert.rejects(box.enqueue(feature('a')),/quota/);});
test('expired login keeps every row untouched, counts no attempt, and resumes after login',async()=>{
 const store=memory();let loggedIn=false;const sent=[];
 const box=new Outbox(store,async f=>{if(!loggedIn){const e=new Error('Login needed');e.auth=true;throw e;}sent.push(f.properties.asset_id);});
 await box.enqueue(feature('a'));await box.enqueue(feature('b'));
 assert.equal(await box.sync(),0);assert.equal(box.authNeeded,true);
 const rows=await store.all();assert.equal(rows.length,2);assert.ok(rows.every(r=>r.attempts===0));
 loggedIn=true;box.authNeeded=false;assert.equal(await box.sync(),2);assert.deepEqual(sent,['a','b']);assert.equal((await store.all()).length,0);
});
