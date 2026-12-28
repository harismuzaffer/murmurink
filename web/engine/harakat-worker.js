// Adds harakat in a thread of its own, so that no recognised word ever waits for them.
import { SentenceHarakat } from "./sentence-harakat.js";
import { Vowels } from "./vowels.js";

let vowels = null;
let sentences = null;
let id = 0; // of the recording: every answer names it

const actions = {
  async load({ program, model, characters }) {
    const [code, weights, numbers] = await Promise.all([program.arrayBuffer(), model.arrayBuffer(), characters.text()]);
    vowels = await Vowels.load(await WebAssembly.compile(code), new Uint8Array(weights), JSON.parse(numbers));
    self.postMessage({ type: "loaded" });
  },

  start(order) {
    id = order.id;
    sentences = new SentenceHarakat((words) => vowels.add(words));
  },

  // The settled words so far, and those that may still change.
  words({ settled, newest }) {
    const began = performance.now();
    const words = sentences.add(settled, newest);
    self.postMessage({ type: "marked", id, words, ms: performance.now() - began });
  },
};

self.onmessage = async ({ data }) => {
  try {
    await actions[data.type](data);
  } catch (error) {
    console.error(error);
    self.postMessage({ type: "failed", id, reason: String(error) }); // the words simply stay without harakat
  }
};
