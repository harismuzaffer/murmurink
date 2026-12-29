// What this browser can do for the recogniser.
import { canShareMemory } from "./threads.js";

// The smallest programs that use one instruction of each kind; a browser without it calls them invalid.
const SIMD = [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 10, 1, 8, 0, 65, 0, 253, 15, 253, 98, 11];
const RELAXED_SIMD = [0, 97, 115, 109, 1, 0, 0, 0, 1, 5, 1, 96, 0, 1, 123, 3, 2, 1, 0, 10, 15, 1, 13, 0,
  65, 1, 253, 15, 65, 2, 253, 15, 253, 128, 2, 11];
const MOST_HELPERS = 3; // more were not faster on 8 cores, and phones have two to four fast ones

const isValid = (program) => typeof WebAssembly === "object" && WebAssembly.validate(Uint8Array.from(program));

export function canRun() {
  return isValid(SIMD) && typeof Worker === "function";
}

// How many threads besides the first, and which program of the manifest fits this browser.
// `simple` is the program for one thread, for a browser that promises shared memory but does not give it.
export function chooseProgram(threads = Infinity) {
  const cores = navigator.hardwareConcurrency || 1;
  const helpers = canShareMemory() ? Math.min(MOST_HELPERS, Math.floor(cores / 2) - 1, threads - 1) : 0;
  const name = isValid(RELAXED_SIMD) ? "engine-relaxed" : "engine";
  return helpers > 0 ? { name: `${name}-threads`, helpers, simple: name } : { name, helpers: 0 };
}
