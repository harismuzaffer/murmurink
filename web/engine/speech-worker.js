// The recogniser in its own thread. The page sends audio at any time; the worker reads all that has come, then answers.
import { Pacer } from "./pace.js";
import { SAMPLE_RATE } from "./recording.js";
import { Threads } from "./threads.js";
import { TinyEngine } from "./tinyasr.js";

let engine = null;
const pacer = new Pacer(); // knows from one recording to the next how fast this device is
let recording = null;
let id = 0; // of the recording: every answer names it
let waiting = []; // audio that has not been read yet
let isStopping = false;
let isScheduled = false;

const actions = { load, follow, start, audio, stop, cancel };

self.onmessage = async ({ data }) => {
  try {
    await actions[data.type](data);
  } catch (error) {
    fail(error);
  }
};

function fail(error) {
  console.error(error);
  cancel();
  self.postMessage({ type: "failed", id, reason: String(error) });
}

async function load({ program, pack, voice, helpers }) {
  const began = performance.now();
  const [code, voiceBytes, packBytes] = await Promise.all([program, voice, pack].map((file) => file.arrayBuffer()));
  const read = performance.now();
  const compiled = await WebAssembly.compile(code);
  const ready = performance.now();
  engine = await loadWithThreads(compiled, readerOf(packBytes), new Uint8Array(voiceBytes), helpers);
  const done = performance.now();
  self.postMessage({
    type: "loaded", ms: done - began, memory: engine.memorySize,
    steps: { read: read - began, compile: ready - read, load: done - ready }, // for the device test
  });
}

function loadWithThreads(program, pack, voice, helpers) {
  return TinyEngine.load(program, pack, voice, { threads: helpers ? new Threads(helpers) : null });
}

// The engine reads the pack in 1,351 small steps. Each one from a Blob takes a phone milliseconds, so the pack is in memory
// while it loads; the browser takes that memory back afterwards.
function readerOf(bytes) {
  return { size: bytes.byteLength, read: (offset, size) => new Uint8Array(bytes, offset, size) };
}

// The files for recordings that follow the speaker, as Blobs by name. They stay on the disk until one is needed; that is in
// the middle of a recording, where nothing can wait for a promise.
function follow({ files }) {
  const read = (blob) => () => readerOf(new FileReaderSync().readAsArrayBuffer(blob));
  engine.follow(Object.fromEntries(Object.entries(files).map(([name, blob]) => [name, read(blob)])));
}

function start({ id: number, language, expected, others }) {
  cancel();
  id = number;
  recording = engine.record(language, { expected, others, pacer });
}

function audio({ pcm }) {
  if (!recording) return;
  waiting.push(new Int16Array(pcm));
  schedule();
}

function stop() {
  if (!recording) return;
  isStopping = true;
  schedule();
}

function cancel() {
  recording?.free();
  recording = null;
  waiting = [];
  isStopping = false;
}

// Work begins only after all messages that are already here have been taken: the engine must get waiting audio in one
// piece, or it falls behind (see docs/tickets/B1.md).
function schedule() {
  if (isScheduled) return;
  isScheduled = true;
  setTimeout(() => {
    isScheduled = false;
    try {
      work();
    } catch (error) {
      fail(error);
    }
  });
}

function work() {
  if (!recording) return;
  if (waiting.length) {
    const samples = joined(waiting);
    waiting = [];
    const { readings } = recording;
    const began = performance.now();
    const transcript = recording.feed(samples);
    self.postMessage({
      type: "heard", id, transcript, seconds: recording.samples / SAMPLE_RATE, ms: performance.now() - began,
      memory: engine.memorySize, isReading: recording.readings > readings, level: pacer.level,
    });
  }
  if (!isStopping) return;
  const began = performance.now();
  const transcript = recording.finish();
  cancel();
  self.postMessage({ type: "finished", id, transcript, ms: performance.now() - began });
}

function joined(chunks) {
  const samples = new Float32Array(chunks.reduce((sum, chunk) => sum + chunk.length, 0));
  let start = 0;
  for (const chunk of chunks) {
    for (let i = 0; i < chunk.length; i++) samples[start + i] = chunk[i] / 32768;
    start += chunk.length;
  }
  return samples;
}
