// Small parts of Python and numpy that give exactly the same results here. The handwriting depends on them: the same
// word and seed must give the same ink on the server and on the device. tests/engine/test_ink.py compares them.

const encoder = new TextEncoder();

const CRC = Uint32Array.from({ length: 256 }, (_, n) => {
  for (let bit = 0; bit < 8; bit++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1;
  return n;
});

// zlib.crc32 of a text in UTF-8.
export function crc32(text) {
  return crc32OfBytes(encoder.encode(text));
}

export function crc32OfBytes(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) crc = CRC[(crc ^ byte) & 0xff] ^ (crc >>> 8);
  return (crc ^ 0xffffffff) >>> 0;
}

const SIZE = 624;

// random.Random(seed) for a seed below 2 ** 32: the Mersenne Twister.
export class PythonRandom {
  constructor(seed) {
    const state = new Uint32Array(SIZE);
    state[0] = 19650218;
    for (let i = 1; i < SIZE; i++) state[i] = Math.imul(1812433253, state[i - 1] ^ (state[i - 1] >>> 30)) + i;
    let i = 1;
    const next = () => {
      if (++i < SIZE) return;
      state[0] = state[SIZE - 1];
      i = 1;
    };
    for (let k = 0; k < SIZE; k++) {
      state[i] = (state[i] ^ Math.imul(state[i - 1] ^ (state[i - 1] >>> 30), 1664525)) + seed;
      next();
    }
    for (let k = 0; k < SIZE - 1; k++) {
      state[i] = (state[i] ^ Math.imul(state[i - 1] ^ (state[i - 1] >>> 30), 1566083941)) - i;
      next();
    }
    state[0] = 0x80000000;
    this.state = state;
    this.place = SIZE;
  }

  bits() {
    if (this.place === SIZE) this.refill();
    let y = this.state[this.place++];
    y ^= y >>> 11;
    y ^= (y << 7) & 0x9d2c5680;
    y ^= (y << 15) & 0xefc60000;
    return (y ^ (y >>> 18)) >>> 0;
  }

  refill() {
    const { state } = this;
    for (let i = 0; i < SIZE; i++) {
      const y = (state[i] & 0x80000000) | (state[(i + 1) % SIZE] & 0x7fffffff);
      state[i] = state[(i + 397) % SIZE] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
    }
    this.place = 0;
  }

  random() {
    const high = this.bits() >>> 5;
    const low = this.bits() >>> 6;
    return (high * 67108864 + low) / 9007199254740992;
  }

  uniform(low, high) {
    return low + (high - low) * this.random();
  }

  // The first number of random.gauss(); the second, which Python keeps for the next call, is not needed here.
  gauss(middle, spread) {
    const angle = this.random() * 2 * Math.PI;
    const radius = Math.sqrt(-2 * Math.log(1 - this.random()));
    return middle + Math.cos(angle) * radius * spread;
  }
}

// round(): halves go to the even neighbour.
export function round(number) {
  const below = Math.floor(number);
  const rest = number - below;
  if (rest !== 0.5) return rest < 0.5 ? below : below + 1;
  return below % 2 ? below + 1 : below;
}

export const clip = (number, low, high) => Math.min(Math.max(number, low), high);

// numpy.percentile of a list of numbers.
export function percentile(values, percent) {
  const sorted = Float64Array.from(values).sort();
  const place = (sorted.length - 1) * (percent / 100);
  const below = Math.floor(place);
  const [a, b] = [sorted[below], sorted[Math.min(below + 1, sorted.length - 1)]];
  const share = place - below;
  return share >= 0.5 ? b - (b - a) * (1 - share) : a + (b - a) * share; // as numpy does, for the last digit
}

// --- Text

const SPACE = "\\t-\\r\\x1c- \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000"; // str.isspace()
const SPACES = new RegExp(`[${SPACE}]+`, "u");
const HAS_SPACE = new RegExp(`[${SPACE}]`, "u");
const NOT_PRINTABLE = new RegExp(`[^\\P{C}${SPACE}]`, "gu");

// text.split()
export const split = (text) => text.split(SPACES).filter(Boolean);
export const hasSpace = (text) => HAS_SPACE.test(text);

// Without characters that cannot be seen, and with single spaces. Used for names and own words.
export const tidy = (text) => split(text.replace(NOT_PRINTABLE, "")).join(" ");

// len(text): JavaScript counts rare characters twice.
export function length(text) {
  let count = 0;
  for (const _ of text) count++;
  return count;
}
