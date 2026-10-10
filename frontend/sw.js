'use strict';
const CACHE = 'cors-field-shell-v5-walked-perimeter';
const SHELL = ['/field', '/static/field.css', '/static/field.js', '/static/queue.js', '/static/auth.js', '/static/tank-geometry.js', '/static/vendor/leaflet.js', '/static/vendor/leaflet.css', '/static/vendor/images/layers.png', '/static/vendor/images/layers-2x.png', '/static/vendor/images/marker-icon.png', '/static/vendor/images/marker-icon-2x.png', '/static/vendor/images/marker-shadow.png', '/manifest.webmanifest', '/static/icons/icon-192.png', '/static/icons/icon-512.png', '/static/icons/maskable-512.png'];
self.addEventListener('install', event => event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL))));
self.addEventListener('activate', event => event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(k => k.startsWith('cors-field-shell-') && k !== CACHE).map(k => caches.delete(k)))).then(() => self.clients.claim())));
self.addEventListener('fetch', event => {
  const url = new URL(event.request.url);
  // Never cache API data, uploads, cross-origin tiles or CDN libraries.
  if (event.request.method !== 'GET' || url.origin !== self.location.origin || !SHELL.includes(url.pathname)) return;
  event.respondWith(caches.match(event.request).then(cached => cached || fetch(event.request)));
});
