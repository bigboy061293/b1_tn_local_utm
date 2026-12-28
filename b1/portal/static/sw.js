// Service worker của B1 (cài như ứng dụng): nhận thông báo đẩy và mở đúng trang khi bấm thông báo.
// Không lưu đệm dữ liệu: B1 là hệ thống trực, luôn đọc dữ liệu mới từ máy chủ. Mất mạng thì hiện trang báo mất kết nối.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (e) => {
  if (e.request.mode !== "navigate") return;
  e.respondWith(fetch(e.request).catch(() => new Response(
    `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>B1</title>
     <body style="font-family:system-ui;padding:24px;color:#1d2733"><h1>Mất kết nối</h1><p>Không kết nối được tới máy chủ B1.
     Kiểm tra mạng rồi thử lại.</p><button onclick="location.reload()" style="min-height:44px;padding:0 18px">Thử lại</button></body>`,
    { headers: { "Content-Type": "text/html; charset=utf-8" } })));
});

self.addEventListener("push", (e) => {
  let d = {};
  try { d = e.data ? e.data.json() : {}; } catch { d = { body: e.data?.text() }; }
  e.waitUntil(self.registration.showNotification(d.title || "B1", {
    body: d.body || "", tag: d.tag, renotify: !!d.tag, requireInteraction: !!d.urgent,
    icon: "/portal/static/icons/b1-192.png", badge: "/portal/static/icons/b1-192.png", data: { url: d.url || self.registration.scope },
  }));
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || self.registration.scope, self.location.origin).href;
  e.waitUntil((async () => {
    const wins = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const same = wins.find((w) => w.url.split("#")[0] === url.split("#")[0]);
    if (same) { await same.focus(); if (same.url !== url) same.navigate(url); return; }
    await self.clients.openWindow(url);
  })());
});
