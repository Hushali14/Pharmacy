// Minimal service worker — just enough to make the app installable
// ("Add to Home Screen" / real APK via PWABuilder both require one).
// Deliberately does NOT cache API calls — this app is online-only by
// design (live patient data), so we don't want a stale cached version
// of clinical data ever being shown.

const CACHE_NAME = "neurovista-shell-v1";
const SHELL_FILES = [
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => cache.addAll(SHELL_FILES)).catch(() => {})
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    )
  );
  self.clients.claim();
});

// Network-first for everything (this is a live clinical app) — only
// falls back to cache for the couple of static shell assets if offline.
self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  event.respondWith(
    fetch(event.request).catch(() => caches.match(event.request))
  );
});
