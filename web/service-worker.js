// Keeps the page itself in the browser, so that it opens at once and without a connection. The models are kept by
// engine/files.js. Only for the page without a server; murmurink/server/on_device.py puts the list of files before this:
//   const PAGE = { version, files: { address: checksum } };
//
// All files of a version come from one cache, never some from the old one and some from the new one. A new version is
// fetched beside the one in use, and takes over when a page is opened and no other one is open (see offline.js), or when
// all of them have been closed.
const PAGES = "khatt-page-";
const KEPT = PAGES + PAGE.version;

self.addEventListener("install", (event) => event.waitUntil(keepAll()));
self.addEventListener("activate", (event) => event.waitUntil(begin()));

async function keepAll() {
  const cache = await caches.open(KEPT);
  try {
    await Promise.all(Object.entries(PAGE.files).map(([address, checksum]) => keep(cache, address, checksum)));
  } catch (error) { // no connection, or no room: the version in use stays, and the browser tries again at a later visit
    await caches.delete(KEPT);
    throw error;
  }
}

async function keep(cache, address, checksum) {
  const response = await fetch(address, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${address}: status ${response.status}`);
  // While the server is being updated it could give files of two versions.
  const digest = await crypto.subtle.digest("SHA-256", await response.clone().arrayBuffer());
  const found = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
  if (found !== checksum) throw new Error(`${address} belongs to another version`);
  await cache.put(address, response);
}

async function begin() {
  for (const name of await caches.keys()) if (name.startsWith(PAGES) && name !== KEPT) await caches.delete(name);
  await self.clients.claim(); // the page of the first visit may lose its connection too
}

self.addEventListener("fetch", (event) => {
  const { origin, pathname } = new URL(event.request.url);
  const isMine = event.request.method === "GET" && origin === location.origin && Object.hasOwn(PAGE.files, pathname);
  if (isMine) event.respondWith(answer(event.request, pathname));
});

async function answer(request, address) {
  const kept = await (await caches.open(KEPT)).match(address);
  return kept ?? fetch(request);
}

// A page that has just been opened asks whether this newer version can take its place. The answer is yes or no.
self.addEventListener("message", (event) => event.waitUntil(takeOver(event.ports[0])));

async function takeOver(asker) {
  const pages = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  const isAlone = pages.length <= 1; // another page may be in the middle of a dictation, with files of the old version
  asker.postMessage(isAlone);
  if (isAlone) await self.skipWaiting();
}
