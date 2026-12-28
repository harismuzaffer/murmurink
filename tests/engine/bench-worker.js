// Plays one recording to the engine in a real browser worker; bench.py starts it and prints the answer.
import { TinyEngine } from "/web/engine/tinyasr.js";
import { Threads } from "/web/engine/threads.js";
import { play } from "/tests/play.mjs";

const LONG = 0.03; // seconds; shorter work is not a reading of the window but a step of the first guess

async function bytes(address) {
  const response = await fetch(address);
  if (!response.ok) throw new Error(`${address}: ${response.status}`);
  return new Uint8Array(await response.arrayBuffer());
}

self.onmessage = async ({ data }) => {
  try {
    self.postMessage(await measure(data));
  } catch (error) {
    self.postMessage({ error: `${error}\n${error.stack}` });
  }
};

async function measure({ program, language, clip, helpers, slower }) {
  const [code, pack, voice, wav] = await Promise.all([program, language, "voice", clip].map((name) => bytes(`/file/${name}`)));
  const readings = [];
  const clock = () => {
    const now = slower * performance.now() / 1000;
    readings.push(now);
    return now;
  };
  const began = performance.now();
  const module = await WebAssembly.compile(code);
  const compiled = performance.now();
  const reader = { size: pack.length, read: (offset, size) => pack.subarray(offset, offset + size) };
  const engine = await TinyEngine.load(module, reader, voice, { threads: helpers ? new Threads(helpers) : null, clock });
  const loaded = performance.now();
  readings.length = 0;
  const samples = Float32Array.from(new Int16Array(wav.buffer.slice(44, 44 + ((wav.length - 44) & ~1))), (sample) => sample / 32768);
  const played = play(engine, language, samples, slower);
  const spent = readings.flatMap((time, index) => (index % 2 ? [time - readings[index - 1]] : [])).filter((time) => time > LONG);
  return { ...played, compile_ms: compiled - began, load_ms: loaded - compiled, memory: engine.memorySize, spent };
}
