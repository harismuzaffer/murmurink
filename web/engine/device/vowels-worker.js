// The harakat model in a thread of its own.
import { answerCalls } from "../calls.js";
import { Vowels } from "../vowels.js";

let vowels = null;

answerCalls({
  // The parts of the model, as Blobs.
  async load({ program, model, characters }) {
    const [code, weights, numbers] = await Promise.all([program.arrayBuffer(), model.arrayBuffer(), characters.text()]);
    vowels = await Vowels.load(await WebAssembly.compile(code), new Uint8Array(weights), JSON.parse(numbers));
  },

  add: (words) => vowels.add(words),
});
