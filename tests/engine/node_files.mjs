// The built files of models/browser/ and recordings, for tests that run in Node.
import { readFileSync } from "node:fs";
import { Worker } from "node:worker_threads";
import { gunzipSync } from "node:zlib";

export const ROOT = new URL("../../", import.meta.url).pathname;
const BUILT = `${ROOT}models/browser/`;
const manifest = JSON.parse(readFileSync(`${BUILT}manifest.json`));

// A name of the manifest, or the path of another build of the engine, to compare it.
export function file(name) {
  if (name.endsWith(".wasm")) return readFileSync(name);
  return Buffer.concat(manifest[name].map((part) => gunzipSync(readFileSync(BUILT + part.file))));
}

export function pack(name) {
  const bytes = file(name);
  return { size: bytes.length, read: (offset, size) => bytes.subarray(offset, offset + size) };
}

export function clip(path) {
  const wav = readFileSync(path);
  const start = wav.indexOf("data") + 8; // the test recordings are 16 kHz, 16 bit, mono
  const samples = new Int16Array(wav.buffer.slice(wav.byteOffset + start, wav.byteOffset + start + ((wav.length - start) & ~1)));
  return Float32Array.from(samples, (sample) => sample / 32768);
}

// A helper thread that looks like one of the browser.
export function startWorker() {
  const worker = new Worker(new URL("./node_helper.mjs", import.meta.url));
  return {
    set onmessage(call) { worker.once("message", call); },
    set onerror(call) { worker.once("error", call); },
    postMessage: (data) => worker.postMessage(data),
    terminate: () => worker.terminate(),
  };
}
