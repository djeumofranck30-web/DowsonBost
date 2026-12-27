// Notifications of the candidates, shown even when no page is open. See src/lib/push.ts and services/push.py.
// Nothing is kept for reading offline: every page comes from the server, so an update is seen at once.

self.addEventListener("install", () => self.skipWaiting());
// A touched notification can then use the page already open, instead of opening a second one.
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data.json();
  } catch {
    // Something must still be shown: browsers take the permission back from silent sites.
  }
  const path = message.path || "/";
  event.waitUntil(
    self.registration.showNotification(message.title || "DowsonBost", {
      body: message.body || "",
      icon: "/icons/icon-192.png",
      badge: "/icons/badge-96.png",
      // A second message about the same page replaces the first one, and rings again.
      tag: path,
      renotify: true,
      data: { path },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data.path, self.location.origin).href;
  event.waitUntil(open(url));
});

async function open(url) {
  const [page] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  if (page) {
    try {
      await page.focus();
      if (await page.navigate(url)) return;
    } catch {
      // Not driven from here, for instance while it is loading.
    }
  }
  await self.clients.openWindow(url);
}
