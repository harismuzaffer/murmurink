// The same sound read at other moments. Standard input: a JSON list of { clip, start, level, piece, silence }: a wave file,
// the fields of the start message, a level of native-pace.js, bytes in each piece, and bytes of silence before the sound.
// Prints the final words of each as [text, start, end]. The clock stands still, so the speed of the computer does not matter.
import { readFileSync } from "node:fs";
import { NATIVE } from "../../../web/engine/native-pace.js";
import { startEngine } from "./native.mjs";

const port = startEngine({ threads: 1 });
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
  return answer.events.flatMap((event) => (event.type === "commit" ? event.words : []));
}

for (const { clip, start, level, piece, silence } of JSON.parse(readFileSync(0, "utf8"))) {
  const wav = readFileSync(clip);
  const sound = Buffer.concat([Buffer.alloc(silence), wav.subarray(wav.indexOf("data") + 8)]);
  port.postMessage(JSON.stringify({ pace: NATIVE.levels[level], ...start, type: "start", recording: 1, still: true }));
  const words = [];
  for (let place = 0; place < sound.length; place += piece) {
    port.postMessage(Uint8Array.from(sound.subarray(place, place + piece)).buffer);
    words.push(...await next());
  }
  port.postMessage(JSON.stringify({ type: "stop" }));
  words.push(...await next());
  console.log(JSON.stringify(words.map(({ text, start: from, end }) => [text, from, end])));
}
port.close();
