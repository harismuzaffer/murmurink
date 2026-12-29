// Plays a recording to the native engine in real time, through the same interface as the page:
// `node speak.mjs LANGUAGE clip.wav [speed] [notice]`. Prints JSON: the last transcript and when words were first shown.
import { readFileSync } from "node:fs";
import { startEngine } from "./native.mjs";

const [language, path, speed = "1", notice] = process.argv.slice(2);
globalThis.window = { khattNative: startEngine() };
const { abilities, loadEngine } = await import("../../../web/engine/native-engine.js");
const PIECE = 1600; // 50 ms of 16-bit samples

const wav = readFileSync(path);
const sound = wav.subarray(wav.indexOf("data") + 8);
const engine = await loadEngine({ language });
const work = [];
const changes = [];
const said = [];
let last = null;
await new Promise((resolve) => {
  const socket = engine.connect({
    onWork: ({ ms, behind, isReading, level, memory }) => work.push({ ms, behind, isReading, level, memory }),
    onTranscript(transcript, isFinal) {
      last = { ...transcript, isFinal };
      changes.push([performance.now(), [...transcript.settled, ...transcript.newest].join(" ")]);
    },
  });
  socket.onmessage = ({ data }) => said.push(data);
  socket.onclose = resolve;
  socket.onopen = async () => {
    socket.send(JSON.stringify({ type: "start", language, expected: [], notice: Boolean(notice), others: {} }));
    const began = performance.now();
    for (let place = 0; place < sound.length; place += PIECE) {
      const due = began + (place + PIECE) / 32 / Number(speed);
      await new Promise((next) => setTimeout(next, due - performance.now()));
      socket.send(Uint8Array.from(sound.subarray(place, place + PIECE)).buffer);
    }
    socket.send(JSON.stringify({ type: "stop" }));
  };
});
const busy = work.reduce((sum, { ms }) => sum + ms, 0) / (sound.length / 32) ;
console.log(JSON.stringify({ abilities: await abilities(), loadTime: engine.loadTime, last, said, changes: changes.length,
  busy, level: work.at(-1).level, memory: Math.max(...work.map((one) => one.memory)) / 1e6, behind: Math.max(...work.map((one) => one.behind)) }));
window.khattNative.close();
