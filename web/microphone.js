// The microphone, as a stream of 20 ms chunks of 16 kHz mono int16 audio.
import { Problem } from "./problem.js";

const PROBLEMS = {
  NotAllowedError: "mic_refused",
  SecurityError: "mic_refused",
  NotFoundError: "mic_missing",
  OverconstrainedError: "mic_missing",
  NotReadableError: "mic_in_use",
  AbortError: "mic_in_use",
};

export class Microphone {
  // onChunk(ArrayBuffer) for each chunk; onLost() if the microphone is unplugged or its permission removed.
  // Both can be replaced while it runs, which hands the sound over from one chunk to the next.
  static async open(onChunk, onLost) {
    if (!navigator.mediaDevices?.getUserMedia) throw new Problem("mic_missing");
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        // Echo and noise filters are made for calls: they add delay and can eat soft consonants.
        audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true },
      });
    } catch (error) {
      throw new Problem(PROBLEMS[error.name] ?? "mic_failed", { cause: error });
    }
    const microphone = new Microphone(stream, onChunk, onLost);
    try { // from here on a failure must also switch the microphone off
      await microphone.start();
    } catch (error) {
      await microphone.close();
      throw error instanceof Problem ? error : new Problem("mic_failed", { cause: error });
    }
    return microphone;
  }

  constructor(stream, onChunk, onLost) {
    Object.assign(this, { stream, onChunk, onLost });
  }

  async start() {
    this.context = new AudioContext({ latencyHint: "interactive" });
    try {
      await this.context.audioWorklet.addModule("/static/recorder-worklet.js");
    } catch (error) {
      throw new Problem("server_down", { cause: error }); // the file could not be fetched
    }
    this.recorder = new AudioWorkletNode(this.context, "recorder", { numberOfOutputs: 0 });
    this.finished = new Promise((resolve) => {
      this.recorder.port.onmessage = ({ data }) => (data === "done" ? resolve() : this.onChunk(data));
    });
    this.context.createMediaStreamSource(this.stream).connect(this.recorder);
    this.stream.getAudioTracks()[0].onended = () => this.onLost();
    await this.context.resume();
  }

  // Resolves once the last, partly filled chunk has been handed over.
  async stop() {
    this.recorder.port.postMessage("stop");
    const giveUp = new Promise((resolve) => setTimeout(resolve, 500)); // the audio thread may be gone already
    await Promise.race([this.finished, giveUp]);
    await this.close();
  }

  async close() {
    this.stream.getTracks().forEach((track) => track.stop());
    if (this.context && this.context.state !== "closed") await this.context.close();
  }
}
