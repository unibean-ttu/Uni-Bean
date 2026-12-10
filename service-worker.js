/* 舊版（v10–v12）Service Worker 的退場檔：
   以前造訪過舊網站的瀏覽器會更新到這個檔案，清除舊快取並解除註冊，
   之後改由新版 sw.js 接手，避免一直看到舊畫面。 */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", event => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.map(k => caches.delete(k)));
    await self.registration.unregister();
    const clients = await self.clients.matchAll({ type: "window" });
    clients.forEach(client => client.navigate(client.url));
  })());
});
