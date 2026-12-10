/* Uni-Bean 豆有所應 v1.0 PWA Service Worker
   - 只快取前端外殼（HTML/CSS/JS/圖片），讓離線時仍可開啟介面與本機收藏。
   - 一律「網路優先」：有網路時永遠取得最新檔案，避免舊版畫面殘留。
   - /api/ 與 /admin 不快取、不攔截，校務資料與管理端一律即時向後端取得。 */
const CACHE = "unibean-v1.0-shell-20261210-direct-points";
const SHELL = [
  "./", "index.html", "styles.css", "風格優化.css", "app.js", "config.js", "校務單位清單.js",
  "manifest.webmanifest", "images/logo-mascot-trim.png", "images/logo-full-trim.png",
  "images/icon-192.png", "images/icon-512.png"
];

self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", event => {
  event.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (event.request.method !== "GET" || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/admin")) return;
  event.respondWith(
    fetch(event.request)
      .then(response => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then(cache => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request).then(hit => hit || caches.match("index.html")))
  );
});
