// The native recogniser, used like the worker of speech-worker.js: it takes the same messages and gives the same answers.
// The native side says what it heard; recording.js, settling.js and pace.js make transcripts of it, as in the browser.
import { FollowingRecording } from "./native-following.js";
import { NATIVE } from "./native-pace.js";
import { Pacer } from "./pace.js";
import { Recording } from "./recording.js";

const pacer = new Pacer(NATIVE); // knows from one recording to the next how fast this device is

export class NativeSpeech extends EventTarget {
  constructor(bridge) {
    super();
    this.bridge = bridge;
    this.others = null; // for the next recording: languages to follow into, with what is expected in each
    this.recording = null;
    this.waiting = []; // "heard" answers that the page has not looked at yet
    this.alarm = new MessageChannel(); // unlike a timer, it is not slowed down while the page is hidden
    this.alarm.port1.onmessage = () => this.hearWaiting();
    this.onmessage = null;
    this.hear = (answer) => this.take(answer);
    bridge.onrecording = this.hear;
  }

  postMessage(message) {
    if (message.type === "start") this.start(message);
    else if (message.type === "audio") this.bridge.sendBytes(message.pcm);
    else if (message.type === "stop") this.bridge.send({ type: "stop" });
    else this.cancel();
  }

  start({ id, language, expected }) {
    this.id = id;
    this.waiting = [];
    this.native = new ToldEngine(this.bridge, id, this.others);
    const Kind = this.others ? FollowingRecording : Recording;
    this.recording = new Kind(this.native, language, { expected, pacer, clock: () => this.native.time });
  }

  cancel() {
    this.recording = null;
    this.waiting = [];
    this.bridge.send({ type: "cancel" });
  }

  terminate() {
    this.recording = null;
    this.waiting = [];
    this.alarm.port1.close();
    this.bridge.send({ type: "unload" });
    if (this.bridge.onrecording === this.hear) this.bridge.onrecording = null;
  }

  // If the page was busy, several answers are here already: the alarm comes after them, and they are heard as one.
  take(answer) {
    if (!this.recording || answer.recording !== this.id) return;
    if (answer.type === "heard") {
      if (!this.waiting.length) this.alarm.port2.postMessage(null);
      this.waiting.push(answer);
      return;
    }
    this.hearWaiting();
    this.work(answer);
  }

  hearWaiting() {
    const answers = this.waiting;
    this.waiting = [];
    if (answers.length) this.work(joined(answers));
  }

  work(answer) {
    if (!this.recording) return;
    try {
      this.tell(this[answer.type](answer));
    } catch (error) {
      console.error(error);
      this.cancel();
      this.tell({ type: "failed", reason: String(error) });
    }
  }

  heard({ type, samples, seconds, ms, memory, ...news }) {
    const { recording, native } = this;
    const before = native.news.readings;
    native.hear({ ...news, ms });
    if (this.others) recording.holdAfter(news.hold);
    const transcript = recording.feed({ length: samples }); // the samples themselves are on the native side
    return { type, transcript, seconds, ms, memory, isReading: news.readings > before, level: pacer.level };
  }

  finished({ type, ms, events }) {
    this.native.hear({ ...this.native.news, events, ms });
    const transcript = this.recording.finish();
    this.recording = null;
    return { type, transcript, ms };
  }

  failed({ type, code, reason }) {
    console.error("The native recogniser failed", code); // the reason may quote what was said
    this.recording = null;
    return { type, reason };
  }

  tell(answer) {
    const event = new MessageEvent("message", { data: { ...answer, id: this.id } });
    this.onmessage?.(event);
    this.dispatchEvent(event);
  }
}

// Several "heard" answers as one, as if the sound had come in one piece.
function joined(answers) {
  const sum = (name) => answers.reduce((total, answer) => total + answer[name], 0);
  return { ...answers.at(-1), samples: sum("samples"), ms: sum("ms"), events: answers.flatMap(({ events }) => events) };
}

// Stands where recording.js expects the TinyEngine of tinyasr.js, and its session at once. What a session would compute has
// been computed already: `hear` gives it, then `push` or `finish` hands it over.
class ToldEngine {
  constructor(bridge, recording, others) {
    this.bridge = bridge;
    this.message = { recording, ...(others && { others }) };
    this.news = { events: [], readings: 0 };
    this.time = 0; // seconds of work: the clock by which Recording measures how long a step took
  }

  open(language, { expected, pace }) {
    this.bridge.send({ ...this.message, type: "start", language, expected, pace });
    return this;
  }

  setPace(pace) {
    this.bridge.send({ type: "pace", recording: this.message.recording, pace });
  }

  hear(news) {
    this.news = news;
  }

  push() {
    this.time += this.news.ms / 1000;
    return this.news.events;
  }

  finish() {
    return this.push();
  }

  get readings() {
    return this.news.readings;
  }

  free() {} // the native side does that after "finished" or "cancel"
}
