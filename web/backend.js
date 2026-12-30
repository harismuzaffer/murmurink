// Who does the work behind the page: the server, or this device itself. This is the only place that decides it.
//
// The Android app puts `khattNative` on the page, and a server that was started with --on-device says so in index.html.
// In both cases nothing is asked of a server. Otherwise none of the files for the device is loaded. `khattTryDevice` is only
// for tests: the device with the programs of the browser, from any server.
import { accountQuery } from "./account.js";
import { api as server } from "./api.js";

export const isApp = "khattNative" in window;
const isWebsite = document.querySelector("meta[name=khatt-on-device]")?.content === "yes";

if (isWebsite && !isApp) await (await import("./offline.js")).keepPage();
const device = isApp || isWebsite || "khattTryDevice" in window ? (await import("./device.js")).openDevice() : null;

export const api = device?.api ?? server;

// A connection for one recording. The device gives something that is used like a WebSocket.
export function connect() {
  if (device) return device.connect();
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return new WebSocket(`${scheme}://${location.host}/ws/dictate${accountQuery}`);
}

// How many bytes must be downloaded before { language, harakat } can be used. The server has everything.
export async function missing(wishes) {
  return device ? device.missing(wishes) : 0;
}

// Gets { language, harakat } ready before somebody speaks. `signal` stops a download, onProgress(done, total) counts its
// bytes. Resolves to { isKept }: false if the browser will have to download it again next time.
export async function prepare(wishes, options) {
  return device ? device.getReady(wishes, options) : { isKept: true };
}
