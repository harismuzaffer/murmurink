// The recogniser in its own thread. The page sends audio at any time; the worker reads all that has come, then answers.
import { Recording, SAMPLE_RATE } from "./recording.js";
import { Threads } from "./threads.js";
import { TinyEngine } from "./tinyasr.js";

let engine = null;
let recording = null;
let id = 0; // of the recording: every answer names it
let waiting = []; // audio that has not been read yet
let isStopping = false;
let isScheduled = false;

const actions = { load, start, audio, stop, cancel };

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
  const [code, voiceBytes] = await Promise.all([program.arrayBuffer(), voice.arrayBuffer()]);
  const began = performance.now();
  engine = await loadWithThreads(await WebAssembly.compile(code), readerOf(pack), new Uint8Array(voiceBytes), helpers);
  self.postMessage({ type: "loaded", ms: performance.now() - began, memory: engine.memorySize });
}

function loadWithThreads(program, pack, voice, helpers) {
  return TinyEngine.load(program, pack, voice, { threads: helpers ? new Threads(helpers) : null });
}

// The engine reads the pack in small steps and cannot wait, so this uses the reader that answers at once.
function readerOf(blob) {
  const reader = new FileReaderSync();
  return {
    size: blob.size,
    read: (offset, size) => new Uint8Array(reader.readAsArrayBuffer(blob.slice(offset, offset + size))),
  };
}

function start(order) {
  cancel();
  id = order.id;
  recording = new Recording(engine, order.language);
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
    const began = performance.now();
    const transcript = recording.feed(samples);
    self.postMessage({
      type: "heard", id, transcript, seconds: recording.samples / SAMPLE_RATE, ms: performance.now() - began,
      memory: engine.memorySize,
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
