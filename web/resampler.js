// Turns audio of any sample rate into 16 kHz, one block at a time.
//
// Each output sample is a weighted sum of the input around it (a windowed sinc). The weights also
// remove sounds above 8 kHz, which would otherwise fold back into the speech as noise.

export const OUTPUT_RATE = 16000;
const LOBES = 16; // more gives a sharper cut-off; the delay is LOBES / 16000 s = 1 ms

export class Resampler {
  constructor(inputRate) {
    const divisor = greatestCommonDivisor(inputRate, OUTPUT_RATE);
    // The step from one output sample to the next, in input samples, is stepUp / phases.
    this.phases = OUTPUT_RATE / divisor;
    this.stepUp = inputRate / divisor;
    const cutoff = Math.min(1, OUTPUT_RATE / inputRate) * 0.94;
    this.reach = Math.ceil(LOBES / Math.min(1, OUTPUT_RATE / inputRate));
    this.weights = [];
    for (let phase = 0; phase < this.phases; phase++) {
      this.weights.push(makeWeights(phase / this.phases, this.reach, cutoff));
    }
    this.history = new Float32Array(2 * this.reach); // silence before the first sample
    this.phase = 0;
    this.position = this.reach; // input sample just before the next output sample
  }

  // Returns the output samples that can be computed so far.
  process(input) {
    const samples = new Float32Array(this.history.length + input.length);
    samples.set(this.history);
    samples.set(input, this.history.length);
    const output = [];
    while (this.position + this.reach < samples.length) {
      const weights = this.weights[this.phase];
      const first = this.position - this.reach + 1;
      let sum = 0;
      for (let i = 0; i < weights.length; i++) sum += weights[i] * samples[first + i];
      output.push(sum);
      this.phase += this.stepUp;
      this.position += Math.floor(this.phase / this.phases);
      this.phase %= this.phases;
    }
    const used = Math.min(samples.length, Math.max(0, this.position - this.reach + 1));
    this.history = samples.slice(used);
    this.position -= used;
    return output;
  }
}

function makeWeights(offset, reach, cutoff) {
  const weights = new Float32Array(2 * reach);
  let total = 0;
  for (let i = 0; i < weights.length; i++) {
    const distance = i - reach + 1 - offset;
    const x = Math.PI * distance * cutoff;
    const sinc = x === 0 ? 1 : Math.sin(x) / x;
    const window = 0.5 + 0.5 * Math.cos((Math.PI * distance) / reach);
    weights[i] = sinc * window;
    total += weights[i];
  }
  return weights.map((weight) => weight / total); // keeps the loudness unchanged
}

function greatestCommonDivisor(a, b) {
  return b ? greatestCommonDivisor(b, a % b) : a;
}
