// What happens in a long dictation on a device that is too slow: `node slow.mjs LANGUAGE ROUNDS SLOWER... `
// Plays the public recording of web/engine/samples/ several times without a break. Time is counted, not spent (play.mjs): the
// processor time of each step, SLOWER times, so that other programs on this computer hardly matter. Prints when the page would have
// told the user that the device is slow (5 s behind), and when it would have stopped listening (30 s).
// docs/tickets/O3.md has the results.
import { loadavg } from "node:os";
import { TinyEngine } from "../../web/engine/tinyasr.js";
import { clip, file, pack, ROOT } from "./node_files.mjs";
import { play } from "./play.mjs";

const [language, rounds, ...factors] = process.argv.slice(2);
const LONG = 0.03; // seconds of this computer; shorter work is a step of the stream, not a reading
const LIMITS = [5, 30]; // seconds behind

const processorTime = () => {
  const { user, system } = process.cpuUsage();
  return (user + system) / 1e6;
};
const one = clip(`${ROOT}web/engine/samples/${language}.wav`);
const samples = new Float32Array(one.length * rounds);
for (let round = 0; round < rounds; round++) samples.set(one, round * one.length);

for (const slower of factors.map(Number)) {
  const times = [];
  const clock = () => {
    const now = slower * processorTime();
    times.push(now);
    return now;
  };
  const engine = await TinyEngine.load(new WebAssembly.Module(file("engine-relaxed")), pack(language), file("voice"), { clock });
  times.length = 0;
  const { walls, busy, level, seconds, finish_ms: finish, final_words: words } = play(engine, language, samples, slower, processorTime);
  const work = times.flatMap((time, i) => (i % 2 ? [time - times[i - 1]] : [])).filter((time) => time > LONG * slower).sort((a, b) => a - b);
  const behind = walls.map(([now, done]) => Math.min(now, seconds) - done); // as BrowserEngine counts it, after each step
  const stops = LIMITS.map((limit) => {
    const place = behind.findIndex((late) => late > limit);
    return place < 0 ? `never over ${limit} s` : `over ${limit} s after ${walls[place][0].toFixed(0)} s`;
  });
  console.log(`${language}, ${seconds.toFixed(0)} s, ${slower} times slower: a reading takes ${Math.round(1000 * work[work.length >> 1])} ms,`,
    `busy ${Math.round(100 * busy / seconds)}%, level ${level} at the end, at most ${Math.max(...behind).toFixed(1)} s behind`,
    `(${stops.join(", ")}), last words ${(finish / 1000).toFixed(1)} s, ${words.length} words, load ${loadavg()[0].toFixed(1)}`);
}
