// Learns from grey pictures that Python unpacked: `node learn.mjs OUTPUT [STOP] < given.json`,
// { pages, language, writes }, each page { file, grey, height, width, text } where `grey` names a file with the grey bytes. STOP is the progress at which it is stopped.
// Writes OUTPUT/profile.json and OUTPUT/ink.npz, and prints { problem, page, progress, ms }.
import { readFileSync, writeFileSync } from "node:fs";
import { Bridge } from "../../../web/engine/native-bridge.js";
import { learnNatively } from "../../../web/engine/native-learning.js";
import { startEngine } from "./native.mjs";

const STRIP = 128; // rows, as learning/picture.js
const [output, stopAt] = process.argv.slice(2);
const port = startEngine();
const { pages, language, writes } = JSON.parse(readFileSync(0));
const control = new AbortController();
const progress = [];
let stoppedAt = 0;

// Node cannot unpack pictures. `file` is a real one, so that the checks run, and the grey rows are beside it.
async function unpack(_file, page, { begin, add }) {
  const { grey, height, width } = pages[page - 1];
  const bytes = readFileSync(grey);
  begin(height, width);
  for (let row = 0; row < height; row += STRIP) add(Uint8Array.from(bytes.subarray(row * width, (row + STRIP) * width)));
}

const began = performance.now();
const result = {};
try {
  const learned = await learnNatively(new Bridge(port), pages.map(({ file, text }) => ({ file: new Blob([readFileSync(file)]), text })), {
    language, writes, unpack, signal: control.signal,
    onProgress(share) {
      progress.push(share);
      if (stopAt && share >= Number(stopAt)) {
        stoppedAt = performance.now();
        control.abort(new Error("stopped by the user"));
      }
    },
  });
  writeFileSync(`${output}/profile.json`, learned.profile);
  writeFileSync(`${output}/ink.npz`, learned.ink);
} catch (error) {
  Object.assign(result, { problem: error.code ?? null, page: error.page, message: error.message });
}
result.ms = performance.now() - began;
if (stoppedAt) {
  // The engine confirms when its thread has really ended.
  await new Promise((resolve) => port.addEventListener("message", ({ data }) => JSON.parse(data).code === "stopped" && resolve()));
  result.endedAfter = performance.now() - stoppedAt;
}
console.log(JSON.stringify({ ...result, progress }));
port.close();
