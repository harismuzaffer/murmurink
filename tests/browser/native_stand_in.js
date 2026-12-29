// Takes the place of web/engine/native-engine.js for the tests of the page: the same four functions, but a test decides what
// is heard and learned. `window.phone` is how it does that.
import { Problem } from "/static/problem.js";

const phone = (window.phone = {
  able: { languages: ["ar", "en", "ur"], harakat: true, notice: true, ...window.khattAble },
  loaded: [], // languages, in the order in which they were loaded
  starts: [], // start messages
  bytes: 0, // of sound
  isSlow: false, // true: after a stop the last words wait until the test calls recording.finish()
  // Words of the recording: [{ text, settled, language }]. The times are made up.
  say(words, isFinal = false) {
    const settled = words.filter((word) => word.settled !== false);
    const newest = words.filter((word) => word.settled === false);
    const all = [...settled, ...newest];
    const { notice, language } = phone.starts.at(-1);
    phone.recording.onTranscript({
      settled: settled.map(({ text }) => text), newest: newest.map(({ text }) => text),
      times: settled.map((_, i) => [i / 2, i / 2 + 0.4]),
      ...(notice && { languages: all.map((word) => word.language ?? language), language: all.at(-1)?.language ?? language }),
    }, isFinal);
    phone.words = words;
  },
  learn: { seconds: 1, problem: null, page: 1 },
});

export const abilities = async () => phone.able;

export async function loadEngine({ language }) {
  phone.loaded.push(language);
  return { connect: (calls) => new Recording(calls), close() {} };
}

class Recording {
  constructor({ onTranscript, onWork }) {
    Object.assign(this, { onTranscript, onWork, readyState: WebSocket.CONNECTING });
    phone.recording = this;
    phone.words = [];
    setTimeout(() => {
      this.readyState = WebSocket.OPEN;
      this.onopen?.();
    });
  }

  send(message) {
    if (message instanceof ArrayBuffer) {
      phone.bytes += message.byteLength;
      return;
    }
    const order = JSON.parse(message);
    if (order.type === "start") phone.starts.push(order);
    if (order.type === "stop" && !phone.isSlow) this.finish();
  }

  finish() {
    phone.say(phone.words.map((word) => ({ ...word, settled: true })), true);
    this.close();
  }

  answer(message) {
    this.onmessage?.({ data: JSON.stringify(message) });
  }

  close() {
    if (this.readyState === WebSocket.CLOSED) return;
    this.readyState = WebSocket.CLOSED;
    this.onclose?.();
  }
}

// A fatha after every Arabic letter: wrong Arabic, but a longer word with the same letters.
export const addHarakat = async (words) => words.map((word) => word.replace(/[\u0621-\u064a]/g, "$&\u064e"));

// Gives the handwriting of the test, or the problem that it has chosen.
export async function learnHandwriting(pages, { onProgress, signal }) {
  phone.learned = pages.map(({ file, text }) => [file.size, text]);
  phone.wasStopped = false;
  signal.addEventListener("abort", () => (phone.wasStopped = true));
  for (let step = 0; step < 10; step++) {
    await new Promise((resolve) => setTimeout(resolve, 100 * phone.learn.seconds));
    signal.throwIfAborted();
    onProgress(step / 10);
  }
  if (phone.learn.problem) throw new Problem(phone.learn.problem, { page: phone.learn.page });
  const read = async (name) => new Uint8Array(await (await fetch(`/test/${name}`)).arrayBuffer());
  return { profile: await read("profile.json"), ink: await read("ink.npz") };
}
