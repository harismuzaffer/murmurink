// The page's own work for the answers of the native engine, which are made up here.
// `node answers.mjs hour`: 60 minutes of speech, 50 answers a second; prints for each ten minutes the milliseconds of the
//     page for one answer, and the same with a handwriting for one new word.
// `node answers.mjs busy`: the same answers one by one, and in heaps as if the page had been busy.
// `node answers.mjs forget`: recordings that forget words long settled, and recordings that keep them all.
import { FollowingRecording } from "../../../web/engine/native-following.js";
import { NativeSpeech } from "../../../web/engine/native-speech.js";
import { Recording } from "../../../web/engine/recording.js";
import { TextMessages } from "../../../web/engine/text-messages.js";

const STEP = 0.02; // seconds between two answers
const WORD = 0.4; // seconds of each word
const OPEN = 12; // words that the engine still changes
const VOCABULARY = "في البيت كبير قال كتب كاتب من إلى هذا الذي ذهب يوم المدرسة الطالب".split(" ");

function* made(seconds) {
  let [count, open] = [0, []];
  for (let step = 1; step * STEP <= seconds; step++) {
    const now = step * STEP;
    const events = [];
    if (now >= (count + 1) * WORD) {
      open = [...open, { text: VOCABULARY[count % VOCABULARY.length], start: count * WORD, end: (count + 1) * WORD }];
      count++;
      if (open.length > OPEN) events.push({ type: "commit", words: open.splice(0, OPEN / 2) });
      events.push({ type: "partial", open: [...open], tail: [] });
    }
    yield { type: "heard", recording: 1, samples: 320, seconds: now, events, hold: null, readings: count, ms: 5, memory: 1 };
  }
}

function listen() {
  const speech = new NativeSpeech({ send() {}, sendBytes() {} });
  speech.postMessage({ type: "start", id: 1, language: "ar", expected: [] });
  return speech;
}

const middle = (numbers) => [...numbers].sort((a, b) => a - b)[Math.floor(numbers.length / 2)];
const parts = (numbers) => Array.from({ length: 6 }, (_, i) => middle(numbers.slice(i * numbers.length / 6, (i + 1) * numbers.length / 6)));
const turn = () => new Promise((resolve) => setImmediate(resolve));

async function hour() {
  const speech = listen();
  const texts = new TextMessages();
  const [times, transcripts] = [[], []];
  for (const answer of made(3600)) {
    const heard = new Promise((resolve) => (speech.onmessage = ({ data }) => {
      if (data.transcript?.newest.length) {
        texts.next(data.transcript);
        transcripts.push(data.transcript);
      }
      resolve();
    }));
    const began = performance.now();
    speech.take(answer);
    await heard;
    if (answer.events.length) times.push(performance.now() - began); // the others do even less
  }
  return { answer: parts(times), word: parts(await withHandwriting(transcripts)), words: transcripts.at(-1).settled.length };
}

// How long web/engine/device/recording.js works on each transcript.
async function withHandwriting(transcripts) {
  globalThis.WebSocket = { CONNECTING: 0, OPEN: 1, CLOSED: 3 };
  const { DeviceSocket } = await import("../../../web/engine/device/recording.js");
  let engine = null;
  const socket = new DeviceSocket({
    log: console.error,
    abilities: async () => ({ languages: ["ar"], harakat: false }),
    ownWords: async () => [],
    inker: { open: async () => {}, draw: async (_, text, seed) => ({ src: `${text}${seed}` }) },
    words: { ask: async (what) => (what === "expected" ? { ar: [] } : []) },
    speechFor: async () => ({ connect: (calls) => (engine = calls, { close() {} }) }),
  });
  await new Promise((resolve) => (socket.onopen = resolve));
  socket.send(JSON.stringify({ type: "start", handwriting: "one" }));
  while (!engine) await turn();
  const times = [];
  for (const transcript of transcripts) {
    const isOut = new Promise((resolve) => (socket.onmessage = resolve));
    const began = performance.now();
    engine.onTranscript(transcript, false);
    await isOut;
    times.push(performance.now() - began);
    await turn();
  }
  return times;
}

async function busy() {
  const play = async (heap) => {
    const speech = listen();
    const said = [];
    speech.onmessage = ({ data }) => said.push(data);
    const answers = [...made(60)];
    for (let i = 0; i < answers.length; i += heap) {
      const before = said.length;
      for (const answer of answers.slice(i, i + heap)) speech.take(answer);
      while (said.length === before) await turn();
    }
    speech.take({ type: "finished", recording: 1, ms: 5, events: [] });
    return { answers: said.length, seconds: said.at(-2).seconds, settled: said.at(-1).transcript.settled, ms: said.reduce((sum, { ms }) => sum + ms, 0) };
  };
  return [await play(1), await play(50)];
}

function forget() {
  let seed = 1;
  const chance = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const any = (list) => list[Math.floor(chance() * list.length)];
  const result = { transcripts: 0, turns: 0, most: 0, kept: 0, isSame: true };
  for (let number = 0; number < 60; number++) {
    let [events, readings, live, start, now, hold] = [[], 0, [], 0, 0, null];
    const engine = { open: () => engine, setPace() {}, push: () => structuredClone(events), finish: () => [], get readings() { return readings; } };
    const isFollowing = number % 2 === 1;
    const Kind = isFollowing ? FollowingRecording : Recording;
    class Whole extends Kind {
      forgetSettled() {}
    }
    const both = [Kind, Whole].map((One) => new One(engine, "ar", number % 3 ? {} : { pacer: null }));
    for (let step = 0; step < 1500; step++) {
      const length = any([0.02, 0.1, 0.3]);
      now += length;
      events = [];
      if (chance() < 0.4) {
        const from = live.at(-1)?.end ?? now - start - 0.3;
        live = [...live, { text: any(VOCABULARY), start: from, end: Math.max(now - start, from + 0.05) }];
      }
      if (live.length && chance() < 0.15) live[Math.floor(chance() * live.length)] = { ...any(live), text: any(VOCABULARY) };
      if (chance() < 0.2) readings++;
      if (live.length > 4 && chance() < 0.2) events.push({ type: "commit", words: live.splice(0, 1 + Math.floor(chance() * 4)) });
      if (isFollowing && chance() < 0.05) hold = hold === null ? Math.max(0, now - chance() * 2) : null;
      if (isFollowing && hold !== null && chance() < 0.05) {
        events.push({ type: "turn", language: any(["ar", "en", "ur"]), start: hold });
        [start, live] = [hold, []];
        result.turns++;
      }
      const read = Math.floor(chance() * (live.length + 1));
      events.push({ type: "partial", open: live.slice(0, read), tail: live.slice(read) });
      if (isFollowing) for (const one of both) one.holdAfter(hold);
      const [forgetting, whole] = both.map((one) => one.feed({ length: length * 16000 }));
      result.isSame &&= JSON.stringify(forgetting) === JSON.stringify(whole);
      result.transcripts += forgetting ? 1 : 0;
      result.most = Math.max(result.most, both[1].committed.length);
      result.kept = Math.max(result.kept, both[0].committed.length);
    }
  }
  return result;
}

console.log(JSON.stringify(await { hour, busy, forget }[process.argv[2]]()));
process.exit(); // the page's own channels would keep Node waiting
