/* Service worker: the app opens offline and shows the last data it loaded.
   Online: every request goes to the network first (fresh data), and the copy
   is saved. Offline: the saved copy is served. */
const VERSION = "v2";
const CACHE = `tracker-${VERSION}`;
const SHELL = ["./", "index.html", "browse.html", "trends.html", "news.html", "assets/style.css", "assets/app.js",
  "assets/vendor/chart.umd.min.js", "manifest.webmanifest", "icons/icon-192.png", "icons/icon-512.png",
  "icons/maskable-512.png"];
const DATA = ["data/history.csv", "data/status.json", "data/news.json", "data/sparks.json"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE)
    .then((c) => c.addAll(SHELL).then(() => Promise.all(DATA.map((u) => c.add(u).catch(() => {})))))
    .then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => k.startsWith("tracker-") && k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET" || new URL(req.url).origin !== location.origin) return;
  e.respondWith((async () => {
    const cache = await caches.open(CACHE);
    try {
      const fresh = await fetch(req);
      if (fresh.ok) cache.put(req, fresh.clone());
      return fresh;
    } catch (err) {
      const hit = await cache.match(req, { ignoreSearch: true }) ||
        (req.mode === "navigate" ? await cache.match("index.html") : null);
      if (!hit) throw err;
      // mark it so the page can say it is showing saved data
      const h = new Headers(hit.headers); h.set("x-sw-cache", "1");
      return new Response(await hit.blob(), { status: hit.status, statusText: hit.statusText, headers: h });
    }
  })());
});
