// Runs on the browser's audio thread: microphone samples in, 20 ms chunks of 16 kHz int16 out.
import { OUTPUT_RATE, Resampler } from "./resampler.js";

const CHUNK = OUTPUT_RATE / 50;

class Recorder extends AudioWorkletProcessor {
  constructor() {
    super();
    this.resampler = new Resampler(sampleRate); // sampleRate: whatever the browser runs at
    this.chunk = new Int16Array(CHUNK);
    this.filled = 0;
    this.running = true;
    this.port.onmessage = () => this.stop();
  }

  process([channels]) {
    // Firefox keeps calling after stop() while the microphone is connected.
    if (this.running && channels.length) this.take(this.resampler.process(mixDown(channels)));
    return this.running;
  }

  take(samples) {
    for (const sample of samples) {
      this.chunk[this.filled++] = Math.max(-1, Math.min(1, sample)) * 32767;
      if (this.filled === CHUNK) this.send();
    }
  }

  send() {
    const pcm = this.chunk.slice(0, this.filled);
    this.port.postMessage(pcm.buffer, [pcm.buffer]);
    this.filled = 0;
  }

  stop() {
    this.running = false;
    if (this.filled) this.send();
    this.port.postMessage("done");
  }
}

function mixDown(channels) {
  if (channels.length === 1) return channels[0];
  return channels[0].map((_, i) => channels.reduce((sum, channel) => sum + channel[i], 0) / channels.length);
}

registerProcessor("recorder", Recorder);
