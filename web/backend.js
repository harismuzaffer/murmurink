// Who does the work behind the page: the server, or this device itself. This is the only place that decides it.
//
// The Android app puts `khattNative` on the page, and then nothing is asked of a server. The website never gets that far,
// so it loads none of the files for the device. `khattTryDevice` is only for tests: the same without the app, with the
// programs of the browser.
import { accountQuery } from "./account.js";
import { api as server } from "./api.js";

export const isOnDevice = "khattNative" in window || "khattTryDevice" in window;

const device = isOnDevice ? (await import("./device.js")).openDevice() : null;

export const api = device?.api ?? server;

// A connection for one recording. The device gives something that is used like a WebSocket.
export function connect() {
  if (device) return device.connect();
  const scheme = location.protocol === "https:" ? "wss" : "ws";
  return new WebSocket(`${scheme}://${location.host}/ws/dictate${accountQuery}`);
}

// Gets the recogniser of a language ready before somebody speaks. The server always is.
export async function prepare(language) {
  await device?.useLanguage(language);
}
