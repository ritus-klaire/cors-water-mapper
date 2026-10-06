/* Persistent outbox; server must upsert by stable asset_id for safe retry. */
(function (root) {
  'use strict';
  class Outbox {
    constructor(store, send) { this.store = store; this.send = send; this.active = null; this.authNeeded = false; }
    async enqueue(feature) {
      await this.store.put({id: feature.properties.asset_id, feature, attempts: 0, error: '', savedAt: new Date().toISOString()});
    }
    sync() {
      if (this.active) return this.active;
      this.active = this.flush().finally(() => { this.active = null; });
      return this.active;
    }
    async flush() {
      let sent = 0;
      for (const row of await this.store.all()) {
        try {
          await this.send(row.feature);
          await this.store.remove(row.id);
          sent++;
        } catch (error) {
          if (error.auth) {
            // Login expired: keep the row exactly as saved, do not count it as a failed attempt, wait for a new login.
            this.authNeeded = true;
            row.error = 'Login needed';
            await this.store.put(row);
            break;
          }
          row.attempts++;
          row.error = String(error.message || error);
          await this.store.put(row);
          // Stop on network failure; server validation failures stay visible and do not block later rows.
          if (error.network) break;
        }
      }
      return sent;
    }
  }
  function indexedStore() {
    const db = new Promise((resolve, reject) => {
      const request = indexedDB.open('cors-field-v1', 1);
      request.onupgradeneeded = () => request.result.createObjectStore('outbox', {keyPath: 'id'});
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    async function transact(mode, action) {
      const database = await db;
      return new Promise((resolve, reject) => {
        const tx = database.transaction('outbox', mode);
        const request = action(tx.objectStore('outbox'));
        let value;
        request.onsuccess = () => { value = request.result; };
        tx.oncomplete = () => resolve(value);
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error || new Error('Local storage transaction aborted'));
      });
    }
    return {put: row => transact('readwrite', s => s.put(row)), all: () => transact('readonly', s => s.getAll()), remove: id => transact('readwrite', s => s.delete(id))};
  }
  root.CorsQueue = {Outbox, indexedStore};
  if (typeof module !== 'undefined') module.exports = root.CorsQueue;
})(typeof globalThis !== 'undefined' ? globalThis : this);
