/* Service worker: shows job alerts and opens the right job when one is tapped. It caches nothing,
   so the list is never stale. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (e) {
    data = { title: "Job hunt", body: event.data ? event.data.text() : "" };
  }
  const options = {
    body: data.body || "",
    tag: data.tag || undefined,
    renotify: Boolean(data.tag),
    icon: "/icon-192.png",
    badge: "/badge-96.png",
    data: { url: data.url || "/" },
    actions: Array.isArray(data.actions) ? data.actions.slice(0, 2) : [],
  };
  event.waitUntil(self.registration.showNotification(data.title || "New job", options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL((event.notification.data && event.notification.data.url) || "/", self.location.origin);
  if (event.action === "shortlist" || event.action === "skip") target.searchParams.set("action", event.action);
  event.waitUntil((async () => {
    const windows = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
    const open = windows.find((client) => new URL(client.url).origin === self.location.origin);
    if (open) {
      await open.focus();
      if ("navigate" in open) return open.navigate(target.href);
      return undefined;
    }
    return self.clients.openWindow(target.href);
  })());
});
