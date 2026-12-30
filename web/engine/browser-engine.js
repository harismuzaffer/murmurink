// The recogniser and the harakat in this browser, for the page. Nothing that is said leaves the device.
//
//   const engine = await BrowserEngine.load({ folder, language: "ar", harakat: true, onProgress });
//   const socket = engine.connect();   // used like the WebSocket of the server, with the same messages
//   engine.close();                    // gives the memory back
import { chooseProgram } from "./abilities.js";
import { EngineFiles, FileProblem } from "./files.js";
import { TextMessages } from "./text-messages.js";

const SIGN_OF_LIFE = 2000; // ms between "working" messages while the last words are worked out
const SLOW = 5; // seconds of audio not read yet at which the page is asked to stop: the device cannot keep up
const ARABIC = "ar";

export class BrowserEngine {
  patience = SLOW;

  // onProgress(done, total) counts downloaded bytes. Throws a FileProblem, or an Error if the engine does not start.
  // `threads` limits their number, for measurements. `signal` stops a download.
  static async load({ folder, language, harakat = false, onProgress, signal, threads = Infinity }) {
    const program = chooseProgram(threads);
    const order = { folder, language, harakat, onProgress, signal };
    try {
      return await BrowserEngine.start(order, program);
    } catch (error) {
      if (!program.simple || error instanceof FileProblem || signal?.aborted) throw error;
      console.warn("Several threads did not work, so one does it all", error);
      return BrowserEngine.start(order, { name: program.simple, helpers: 0 });
    }
  }

  // The names of the files that speech needs.
  static filesFor(language, program = chooseProgram()) {
    return [program.name, "voice", language];
  }

  static async start({ folder, language, harakat, onProgress, signal }, program) {
    const engine = new BrowserEngine();
    engine.language = language;
    const files = await EngineFiles.open(folder);
    const speech = BrowserEngine.filesFor(language, program);
    const marks = harakat && language === ARABIC ? ["harakat-engine", "harakat", "characters"] : [];
    const blobs = await files.load([...speech, ...marks], onProgress, signal);
    engine.isKept = files.isKept;
    engine.helpers = program.helpers;
    engine.program = program.name;
    engine.longestHarakat = 0; // ms, for the device test
    try {
      engine.speech = startWorker("./speech-worker.js");
      const [name, voice, pack] = speech;
      const loading = [
        ask(engine.speech, { type: "load", program: blobs[name], voice: blobs[voice], pack: blobs[pack], helpers: program.helpers }),
      ];
      if (marks.length) {
        engine.harakat = startWorker("./harakat-worker.js");
        const [code, model, characters] = marks.map((mark) => blobs[mark]);
        loading.push(ask(engine.harakat, { type: "load", program: code, model, characters }));
      }
      const [loaded] = await Promise.all(loading);
      engine.loadTime = loaded.ms;
      engine.startSteps = loaded.steps;
      engine.memory = loaded.memory;
    } catch (error) {
      engine.close();
      throw error;
    }
    return engine;
  }

  // One recording. Only one at a time: a new one ends the one before.
  // Its start message may have `expected`: a list of phrases that are likely to be said.
  // onWork({ seconds, ms, memory, behind, isReading, level }) tells how long each step took, whether all open words were read
  // again, and the level of pace.js.
  // onTranscript({ settled, newest, times }, isFinal) gets the words with the [start, end] of the settled ones.
  connect({ onWork, onTranscript } = {}) {
    this.socket?.close();
    this.socket = new EngineSocket(this, onWork, onTranscript);
    return this.socket;
  }

  close() {
    this.socket?.close();
    this.speech?.terminate();
    this.harakat?.terminate();
  }
}

let recordings = 0;

// Looks like the WebSocket /ws/dictate of the server: docs/ARCHITECTURE.md describes the messages.
class EngineSocket {
  constructor(engine, onWork = () => {}, onTranscript = () => {}) {
    this.engine = engine;
    this.id = ++recordings; // late answers about an earlier recording are ignored
    this.onWork = onWork;
    this.onTranscript = onTranscript;
    this.readyState = WebSocket.CONNECTING;
    this.texts = new TextMessages();
    this.sent = 0; // samples given to the worker
    this.isStopped = false;
    this.isFinal = false;
    this.words = null; // the newest state that the harakat have not seen
    this.isMarking = false;
    engine.speech.onmessage = ({ data }) => this.hear(data);
    engine.speech.onerror = () => this.fail();
    if (engine.harakat) engine.harakat.onmessage = ({ data }) => this.mark(data);
    setTimeout(() => { // the page sets its handlers first
      if (this.readyState !== WebSocket.CONNECTING) return;
      this.readyState = WebSocket.OPEN;
      this.onopen?.();
    });
  }

  send(message) {
    if (this.readyState !== WebSocket.OPEN) return;
    if (typeof message !== "string") {
      this.sent += message.byteLength / 2;
      this.engine.speech.postMessage({ type: "audio", pcm: message });
      return;
    }
    const order = JSON.parse(message);
    if (order.type === "start") this.start(order);
    if (order.type === "stop") this.stop();
  }

  start({ language = ARABIC, harakat = false, expected = [] }) {
    if (language !== this.engine.language) { // the page loads the engine for its language first
      this.answer({ type: "error", code: "bad_request" });
      this.close();
      return;
    }
    this.wantsHarakat = Boolean(harakat && this.engine.harakat);
    this.engine.speech.postMessage({ type: "start", id: this.id, language, expected });
    if (this.wantsHarakat) this.engine.harakat.postMessage({ type: "start", id: this.id });
  }

  stop() {
    this.isStopped = true;
    this.engine.speech.postMessage({ type: "stop" });
    this.life = setInterval(() => this.answer({ type: "working" }), SIGN_OF_LIFE);
  }

  // Answers of the recogniser.
  hear(data) {
    if (this.readyState !== WebSocket.OPEN || data.id !== this.id) return;
    if (data.type === "failed") {
      this.fail();
      return;
    }
    if (data.type === "heard") {
      const behind = this.sent / 16000 - data.seconds;
      this.engine.memory = data.memory; // grows during the first recording
      this.onWork({ ...data, behind });
      if (behind > this.engine.patience && !this.isStopped && !this.wasAsked) {
        this.wasAsked = true;
        this.answer({ type: "please_stop", code: "too_slow" });
      }
    }
    if (data.transcript) this.write(data.transcript, data.type === "finished");
  }

  write(transcript, isFinal) {
    this.isFinal = isFinal;
    if (isFinal) clearInterval(this.life);
    this.onTranscript(transcript, isFinal);
    const message = this.texts.next(transcript, isFinal);
    if (message) this.answer(message);
    if (this.wantsHarakat) {
      this.words = transcript;
      this.askForHarakat();
    } else if (isFinal) {
      this.close();
    }
  }

  // Only the newest state is sent, and only when the last one is done, so nothing queues up on a slow device.
  askForHarakat() {
    if (this.isMarking || !this.words) return;
    this.isMarking = true;
    this.engine.harakat.postMessage({ type: "words", settled: this.words.settled, newest: this.words.newest });
    this.words = null;
  }

  mark({ type, id, ms = 0, words = [] }) {
    if (this.readyState !== WebSocket.OPEN || id !== this.id) return;
    this.isMarking = false;
    this.engine.longestHarakat = Math.max(this.engine.longestHarakat, ms);
    if (type === "failed") this.wantsHarakat = false; // the words stay without
    if (words.length) {
      this.answer({ type: "harakat", from: words[0].id, words: words.map((word) => ({ ...word, ink: null })) });
    }
    if (this.words && this.wantsHarakat) this.askForHarakat();
    else if (this.isFinal) this.close();
  }

  fail() {
    this.answer({ type: "error", code: "speech_failed" });
    this.close();
  }

  answer(message) {
    if (this.readyState === WebSocket.OPEN) this.onmessage?.({ data: JSON.stringify(message) });
  }

  close() {
    if (this.readyState === WebSocket.CLOSED) return;
    this.readyState = WebSocket.CLOSED;
    clearInterval(this.life);
    this.engine.speech.postMessage({ type: "cancel" });
    this.onclose?.();
  }
}

function startWorker(file) {
  return new Worker(new URL(file, import.meta.url), { type: "module" });
}

// Sends an order and waits for its "loaded" answer.
function ask(worker, order) {
  return new Promise((resolve, reject) => {
    worker.onmessage = ({ data }) => (data.type === "loaded" ? resolve(data) : reject(new Error(data.reason)));
    worker.onerror = (event) => reject(new Error(event.message || "the worker did not start"));
    worker.postMessage(order);
  });
}
