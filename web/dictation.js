// One recording: microphone audio to the server, words back.
import { connect } from "./backend.js";
import { Microphone } from "./microphone.js";
import { Problem } from "./problem.js";

const PATIENCE = 15000; // ms without any message after stop; the server sends one every 2 seconds

export class Dictation {
  // onText(message) for each update, onHarakat(message) for marks that come later,
  // onFix(message) for corrections, onLevel(0..1) for each chunk, onStopping(problem or null) when recording stops,
  // onWaiting() while the last words take long, onSlow(isSlow) when this device falls behind or has caught up, onEnd(problem or null) exactly once.
  // `wishes` is what the start message says besides its type: handwriting, language, harakat, fixes.
  constructor({ wishes, onText, onHarakat, onFix, onLevel, onStopping, onWaiting, onSlow, onEnd }) {
    this.wishes = wishes;
    this.onText = onText;
    this.onHarakat = onHarakat;
    this.onFix = onFix;
    this.onLevel = onLevel;
    this.onStopping = onStopping;
    this.onWaiting = onWaiting;
    this.onSlow = onSlow;
    this.onEnd = onEnd;
    this.waiting = []; // audio recorded before the connection is open
    this.stopping = false;
    this.reason = null; // why it stopped, if the user did not ask for it
    this.ended = false;
  }

  async start() {
    this.microphone = await Microphone.open(...this.listeners);
    this.connect();
  }

  get listeners() {
    return [(chunk) => this.send(chunk), () => this.stop(new Problem("mic_lost"))];
  }

  // Go on with the microphone of another recording, which gets its last words from the server meanwhile. What is
  // said from now on waits here until connect() is called. No sound is lost or heard twice.
  takeOver(other) {
    this.microphone = other.microphone;
    [this.microphone.onChunk, this.microphone.onLost] = this.listeners;
    other.microphone = null;
    other.stop();
  }

  connect() {
    this.socket = connect();
    this.socket.onopen = () => {
      this.socket.send(JSON.stringify({ type: "start", ...this.wishes }));
      this.waiting.forEach((message) => this.socket.send(message));
      this.waiting = [];
      if (this.stopping) this.waitForServer();
    };
    this.socket.onmessage = ({ data }) => this.receive(JSON.parse(data));
    this.socket.onclose = () => this.end(new Problem("server_down")); // does nothing after the final text
  }

  send(message) {
    if (message instanceof ArrayBuffer) this.onLevel(loudness(message));
    if (this.socket?.readyState === WebSocket.OPEN) this.socket.send(message);
    else if (!this.ended) this.waiting.push(message);
  }

  receive(message) {
    if (this.stopping) this.waitForServer();
    if (message.type === "error") {
      this.end(new Problem(message.code, message));
      return;
    }
    if (message.type === "please_stop") {
      this.stop(new Problem(message.code, message));
      return;
    }
    if (message.type === "working") {
      this.onWaiting();
      return;
    }
    if (message.type === "slow") {
      if (!this.stopping) this.onSlow(message.is_slow);
      return;
    }
    if (message.type === "harakat") {
      this.onHarakat(message);
      return;
    }
    if (message.type === "fix") {
      this.onFix(message);
      return;
    }
    // Ink that was late may still arrive after the final text.
    this.onText(message);
    if (message.final) this.end(this.reason, { isComplete: true });
  }

  // Stop recording and let the server finish. Everything said so far is still written.
  async stop(reason = null) {
    if (this.stopping || this.ended) return;
    this.stopping = true;
    this.reason = reason;
    this.onStopping(reason);
    await this.microphone?.stop(); // missing if it was unplugged while it was being opened
    if (this.ended) return;
    this.send(JSON.stringify({ type: "stop" }));
    if (this.socket) this.waitForServer();
  }

  waitForServer() {
    clearTimeout(this.timer);
    if (!this.ended) this.timer = setTimeout(() => this.end(new Problem("server_down")), PATIENCE);
  }

  // Once the text is complete the connection stays open for late ink; the server closes it.
  end(problem, { isComplete = false } = {}) {
    if (this.ended) return;
    this.ended = true;
    clearTimeout(this.timer);
    this.microphone?.close(); // missing if it could not be opened
    if (problem && !isComplete) this.socket?.close();
    this.onEnd(problem);
  }
}

function loudness(chunk) {
  const samples = new Int16Array(chunk);
  let sum = 0;
  for (const sample of samples) sum += sample * sample;
  return Math.sqrt(sum / Math.max(1, samples.length)) / 32768;
}
