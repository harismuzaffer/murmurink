// Recordings that follow the speaker into other languages, with the browser's program: node follow.mjs ORDER.json clip.wav...
// ORDER: { language, others: [languages], program, helpers, chunk }; the last three may be left out. Prints one line of JSON for
// each clip: the turns [language, second], the words with their languages and times, the memory, and the milliseconds of the
// longest steps. The clock stands still, so the result does not depend on the computer's speed.
import { TinyEngine } from "../../web/engine/tinyasr.js";
import { Threads } from "../../web/engine/threads.js";
import { clip, file, pack, startWorker } from "./node_files.mjs";

const { language, others, program = "engine-relaxed", helpers = 0, chunk = 1600 } = JSON.parse(process.argv[2]);
const compiled = new WebAssembly.Module(file(program));
const options = { threads: helpers ? new Threads(helpers) : null, startWorker, clock: () => 0 };

async function load() {
  const engine = await TinyEngine.load(compiled, pack(language), file("voice"), options);
  engine.follow(Object.fromEntries(["detector", "voice", ...others].map((name) => [name, () => pack(name)])));
  return engine;
}

const engine = await load();
const before = engine.memorySize;
for (const path of process.argv.slice(3)) {
  const samples = clip(path);
  const turns = [];
  const expected = others.length ? Object.fromEntries(others.map((one) => [one, []])) : null;
  const recording = engine.record(language, { others: expected, pacer: null });
  const apply = recording.apply;
  recording.apply = (events) => {
    turns.push(...events.filter(({ type }) => type === "turn").map((event) => [event.language, event.start]));
    apply.call(recording, events);
  };
  const steps = [];
  for (let place = 0; place < samples.length; place += chunk) {
    const began = performance.now();
    recording.feed(samples.subarray(place, place + chunk));
    steps.push(Math.round(performance.now() - began));
  }
  const { settled, languages = [], times } = recording.finish();
  const longest = steps.map((ms, i) => [ms, (i * chunk) / 16000]).sort(([a], [b]) => b - a).slice(0, 5);
  console.log(JSON.stringify({
    turns, words: settled, languages, times, before, memory: engine.memorySize, longest, work: steps.reduce((sum, ms) => sum + ms, 0),
    seconds: samples.length / 16000,
  }));
}
options.threads?.stop();
