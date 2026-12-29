// Sends sound piece by piece, each after the answer to the one before, with a clock that stands still. So the result does
// not depend on the speed of the computer: `node raw.mjs START.json clip.wav...` prints the native answers for each clip.
import { readFileSync } from "node:fs";
import { startEngine } from "./native.mjs";

const PIECE = 3200; // bytes: 100 ms
const [start, ...paths] = process.argv.slice(2);
const port = startEngine();
const answers = [];
let wake = null;
port.addEventListener("message", ({ data }) => {
  answers.push(JSON.parse(data));
  wake?.();
});
async function next() {
  if (!answers.length) await new Promise((resolve) => (wake = resolve));
  const answer = answers.shift();
  if (answer.type === "failed") throw new Error(answer.reason);
  return answer;
}

for (const path of paths) {
  const wav = readFileSync(path);
  const sound = wav.subarray(wav.indexOf("data") + 8);
  port.postMessage(JSON.stringify({ ...JSON.parse(start), type: "start", recording: 1, still: true }));
  const heard = [];
  for (let place = 0; place < sound.length; place += PIECE) {
    port.postMessage(Uint8Array.from(sound.subarray(place, place + PIECE)).buffer);
    heard.push(await next());
  }
  port.postMessage(JSON.stringify({ type: "stop" }));
  heard.push(await next());
  console.log(JSON.stringify(heard));
}
port.close();
