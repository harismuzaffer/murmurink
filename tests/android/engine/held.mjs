// Holds the native engine up for a while, as a busy phone would, while the page goes on sending sound:
// `node held.mjs clip.wav SECONDS` plays the clip once calmly and once so. Prints JSON: what the page was asked, when it was told that the device is slow, how far
// behind the engine was, how many seconds were sent and read, and both texts.
import { readFileSync } from "node:fs";
import { startEngine } from "./native.mjs";

const SECOND = 32000; // bytes
const CALM = 2; // seconds before the engine is held up
const PIECE = SECOND / 10;

const [path, pause] = [process.argv[2], Number(process.argv[3])];
const port = startEngine();
globalThis.window = { khattNative: port };
const { loadEngine } = await import("../../../web/engine/native-engine.js");
const engine = await loadEngine({ language: "ar" });
const wav = readFileSync(path);
const sound = wav.subarray(wav.indexOf("data") + 8);
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function play(isHeld) {
  const result = { asked: [], slow: [], behind: 0, read: 0 };
  const socket = engine.connect({
    onWork({ behind, seconds }) {
      result.behind = Math.max(result.behind, behind);
      result.read = seconds;
    },
    onTranscript(transcript) {
      result.text = transcript.settled;
    },
  });
  socket.onmessage = ({ data }) => {
    const { type, code, is_slow: isSlow } = JSON.parse(data);
    if (type === "slow") result.slow.push(isSlow);
    else if (type !== "working") result.asked.push(code);
  };
  const isClosed = new Promise((resolve) => (socket.onclose = resolve));
  await new Promise((resolve) => (socket.onopen = resolve));
  socket.send(JSON.stringify({ type: "start", language: "ar", expected: [], notice: false, others: {} }));
  for (let place = 0; place < sound.length; place += PIECE) {
    const second = place / SECOND;
    if (isHeld && second === CALM) port.program.kill("SIGSTOP");
    if (isHeld && second === CALM + pause) port.program.kill("SIGCONT");
    socket.send(Uint8Array.from(sound.subarray(place, place + PIECE)).buffer);
    const isPaused = isHeld && second >= CALM && second < CALM + pause;
    if (!isPaused) await wait(50); // twice as fast as speech; what comes during the pause is sent at once
  }
  socket.send(JSON.stringify({ type: "stop" }));
  await isClosed;
  return result;
}

const calm = await play(false);
const held = await play(true);
console.log(JSON.stringify({ ...held, sent: sound.length / SECOND, texts: [calm.text, held.text] }));
port.close();
