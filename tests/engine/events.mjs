// Prints TinyASR's events for recordings, one line of JSON per call: `node events.mjs engine|engine-relaxed ar clip.wav...`
// The clock stands still, so that the result does not depend on the speed of the computer.
import { TinyEngine } from "../../web/engine/tinyasr.js";
import { clip, file, pack } from "./node_files.mjs";

const PIECE = 1600; // 100 ms
const [program, language, ...paths] = process.argv.slice(2);
const engine = await TinyEngine.load(new WebAssembly.Module(file(program)), pack(language), file("voice"),
  { clock: () => 0 });
for (const path of paths) {
  const session = engine.open(language);
  const samples = clip(path);
  for (let start = 0; start < samples.length; start += PIECE) {
    console.log(JSON.stringify(session.push(samples.subarray(start, start + PIECE))));
  }
  console.log(JSON.stringify(session.finish()));
  session.free();
}
