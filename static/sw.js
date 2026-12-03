// Service worker minimal — fungsinya cuma supaya browser mau menawarkan
// "Pasang aplikasi / Add to Home Screen". Tidak menyimpan cache berat,
// karena halaman ini butuh koneksi internet untuk generate konten.
const CACHE_NAME = 'captlis-shell-v1';
const SHELL_FILES = ['/'];

self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES)).catch(() => {})
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(self.clients.claim());
});

self.addEventListener('fetch', (event) => {
  // Hanya untuk request GET halaman utama; selain itu biarkan lewat ke network normal.
  if (event.request.method !== 'GET') return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
