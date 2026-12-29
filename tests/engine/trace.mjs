// Records what the engine says over time: `node trace.mjs OUT.json PROGRAM LANGUAGE SLOWER HELPERS clip.wav...`
// PACE=server in the environment gives the pace of the server instead of the one of the browser.
// HELPERS is the number of extra threads; they need a program whose name ends in -threads.
import { writeFileSync } from "node:fs";
import { basename } from "node:path";
import { loadavg } from "node:os";
import { TinyEngine } from "../../web/engine/tinyasr.js";
import { clip, file, pack, startWorker } from "./node_files.mjs";
import { Threads } from "../../web/engine/threads.js";
import { play } from "./play.mjs";

const [out, program, language, slower, helpers, ...paths] = process.argv.slice(2);
const LONG = 0.03; // seconds; shorter work is not a reading of the window but a step of the first guess
const options = process.env.PACE === "server" ? { pacer: null } : {};
const readings = []; // the engine asks the clock before and after each piece of work
const clock = () => {
  const now = Number(slower) * performance.now() / 1000;
  readings.push(now);
  return now;
};
const engine = await TinyEngine.load(new WebAssembly.Module(file(program)), pack(language), file("voice"),
  { threads: Number(helpers) ? new Threads(Number(helpers)) : null, startWorker, clock });
const result = [];
for (const path of paths) {
  readings.length = 0;
  const played = play(engine, language, clip(path), Number(slower), undefined, options);
  const spent = readings.flatMap((time, index) => (index % 2 ? [time - readings[index - 1]] : []))
    .filter((time) => time > LONG).sort((a, b) => a - b);
  const at = (share) => Math.round(1000 * spent[Math.floor(share * (spent.length - 1))]);
  result.push({ id: basename(path, ".wav").replace(/^dev(nopause|long)_/, ""), ...played });
  console.log(basename(path), `${played.seconds.toFixed(0)} s, busy ${(100 * played.busy / played.seconds).toFixed(0)}%,`,
    `${spent.length} readings of ${at(0.5)} ms (95%: ${at(0.95)}), finish ${played.finish_ms.toFixed(0)} ms,`,
    `memory ${(engine.memorySize / 1e6).toFixed(0)} MB, load ${loadavg()[0].toFixed(1)}`);
}
writeFileSync(out, JSON.stringify(result));
process.exit(); // the helpers would wait for ever
