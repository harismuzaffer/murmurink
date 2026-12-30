// Ends service-worker.js in browsers that got it while the server ran with --on-device. Without that option the server
// gives this file under the same address, and the next visit gets its page from the server again.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(leave()));

async function leave() {
  for (const name of await caches.keys()) if (name.startsWith("khatt-page-")) await caches.delete(name);
  await self.registration.unregister();
}
