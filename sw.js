// Vigilancia en segundo plano: mantiene la página en caché y avisa al volver.
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(clients.claim()));
self.addEventListener('fetch', e => { e.respondWith(fetch(e.request).catch(() => caches.match(e.request))); });
self.addEventListener('periodicsync', e => {
  if (e.tag === 'vigilancia-live') {
    e.waitUntil(self.registration.showNotification('Cortes Live YouTube', { body: 'La vigilancia del live sigue activa.' }));
  }
});
