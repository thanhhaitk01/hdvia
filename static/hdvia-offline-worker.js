importScripts("/static/hdvia-offline-store.js");

const cacheName = "hdvia-offline-reader-v2";
const shell = "/doc-ngoai-tuyen";
const fontAssets = ["latin", "latin-ext", "vietnamese"].flatMap(subset =>
  [400, 700].map(weight => `/static/fonts/be-vietnam-pro/be-vietnam-pro-${subset}-${weight}-normal.woff2`));
const assets = [shell, "/static/hdvia-offline-store.js", "/static/hdvia-offline-reader.js",
  "/static/hdvia-offline-reader.css", "/static/hdvia-design-tokens.css", "/static/hdvia-display-preferences.js",
  ...fontAssets];
const logoutPaths = new Set(["/logout", "/dang-xuat"]);

self.addEventListener("install", event => {
  event.waitUntil((async () => {
    const cache = await caches.open(cacheName);
    // Cache only the public reader shell and its exact static dependencies.
    await cache.addAll(assets.map(path => new Request(path, {
      cache: "reload", credentials: "omit", redirect: "error"
    })));
    await self.skipWaiting();
  })());
});

self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(name => name.startsWith("hdvia-offline-reader-") && name !== cacheName)
      .map(name => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || request.method !== "GET") return;
  if (logoutPaths.has(url.pathname)) {
    event.respondWith((async () => {
      try {
        await HDVIAOffline.clear();
        for (const client of await self.clients.matchAll()) client.postMessage("offline-vault-cleared");
      } catch (_) {
        // Never prevent the server from clearing the session.
      }
      return fetch(request);
    })());
  } else if (!url.search && url.pathname === shell && request.mode === "navigate") {
    // The shell contains no session data and does not require a network round trip.
    event.respondWith((async () => (await (await caches.open(cacheName)).match(shell)) || fetch(request))());
  } else if (!url.search && assets.includes(url.pathname) && url.pathname !== shell) {
    event.respondWith((async () => (await (await caches.open(cacheName)).match(url.pathname)) || fetch(request))());
  }
});
