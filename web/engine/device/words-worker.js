// Corrections and harakat, in a thread of its own, so that no recognised word ever waits for them.
import { answerCalls } from "../calls.js";
import { readData } from "../data.js";
import { expected } from "../fixes/expected.js";
import { Lists } from "../fixes/lists.js";
import { PhraseFinder } from "../fixes/phrases.js";
import { findSlips } from "../fixes/slips.js";
import { Vowels } from "../vowels.js";
import { Improver } from "./improving.js";

const LONGEST_WORD = 60; // one endless "word" would keep the model busy for minutes

let finder = null; // a promise: the lists are read when they are first needed
let vowels = null;
let improver = null;

const readFinder = () => (finder ??= readData("fixes").then((content) => new PhraseFinder(new Lists(content))));

answerCalls({
  // The parts of the harakat, as Blobs.
  async loadHarakat({ program, model, characters }) {
    const [code, weights, numbers] = await Promise.all([program.arrayBuffer(), model.arrayBuffer(), characters.text()]);
    vowels = await Vowels.load(await WebAssembly.compile(code), new Uint8Array(weights), JSON.parse(numbers));
  },

  // The same words with harakat.
  addHarakat(words) {
    const marked = vowels.add(words.filter(isShort));
    let next = 0;
    return words.map((word) => (isShort(word) ? marked[next++] : word));
  },

  // What to tell the recogniser before a recording.
  async expected({ language, ownWords }) {
    return expected((await readFinder()).lists, language, ownWords.map(({ text }) => text));
  },

  // A new recording begins. Forgets the one before.
  async start({ language, wantsFixes, wantsHarakat, ownWords }) {
    const phrases = wantsFixes ? await readFinder() : null;
    improver = new Improver({
      findFixes: phrases && ((words) => findAll(phrases, words, language, ownWords)),
      addHarakat: wantsHarakat ? (words) => vowels.add(words) : null,
    });
  },

  // The newest words of the recording; returns messages without ink.
  update(state) {
    return improver.update(state);
  },
});

const isShort = (word) => Array.from(word).length <= LONGEST_WORD;

// What the user asked to write in a certain way goes before slips. A finder that fails finds nothing.
function findAll(phrases, words, language, ownWords) {
  const searches = [() => phrases.find(words, language, ownWords), () => findSlips(phrases.lists, words, language)];
  return searches.flatMap((search) => {
    try {
      return search();
    } catch (error) {
      console.error("Looking for fixes failed", error);
      return [];
    }
  });
}
