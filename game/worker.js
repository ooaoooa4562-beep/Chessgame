"use strict";
// The cache contains a public shell, never personalized HTML, API data or Telegram initData.
const CACHE = "chess-offline-v4.1.0";
const root = "/static/nex/";
const assets = [
  "/offline/",
  root + "voice.js?v=2",
  root + "notifications.js?v=1",
  ...[
    "languages.js",
    "app.js",
    "pro.js",
    "studio.js",
    "pro.css",
    "mark.svg",
    "icons.js",
    "soundbank.js",
    "gambit.svg",
    "audio-engine.js",
  ].map((k) => root + k + "?v=8"),
  ...["board.css", "mixer.css", "audio-events.js", "local.js", "chess.js"].map((k) => root + k + "?v=4"),
  ...["latin", "cyrillic"].map((k) => root + "fonts/manrope-" + k + "-wght-normal.woff2"),
];
self.addEventListener("install", (event) =>
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      await cache.addAll(assets.map((path) => new Request(path, { cache: "reload" })));
      await self.skipWaiting();
    })(),
  ),
);
self.addEventListener("activate", (event) =>
  event.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith("chess-offline-") && key !== CACHE) await caches.delete(key);
      await self.clients.claim();
    })(),
  ),
);
self.addEventListener("fetch", (event) => {
  const req = event.request,
    url = new URL(req.url);
  if (req.method !== "GET" || url.origin !== self.location.origin) return;
  if (req.mode === "navigate" && url.pathname === "/") {
    event.respondWith(fetch(req).catch(() => caches.match("/offline/")));
    return;
  }
  if (assets.includes(url.pathname + url.search)) {
    event.respondWith(caches.match(req).then((hit) => hit || fetch(req)));
    return;
  }
  if (
    url.pathname.startsWith(root + "audio/") &&
    !req.headers.has("range") &&
    (url.pathname === root + "audio/voice/manifest.json" ||
      /\/(?:0\d\d|100|[a-f0-9]{20})\.mp3$/.test(url.pathname))
  ) {
    event.respondWith(
      (async () => {
        const cache = await caches.open(CACHE);
        const hit = await cache.match(req);
        if (hit) return hit;
        const response = await fetch(req);
        if (response.status === 200) await cache.put(req, response.clone()).catch(() => {});
        return response;
      })(),
    );
  }
});
