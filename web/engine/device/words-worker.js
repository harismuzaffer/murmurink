// Corrections, and when to add harakat, in a thread of its own, so that no recognised word ever waits for them.
import { answerCalls } from "../calls.js";
import { readData } from "../data.js";
import { expected } from "../fixes/expected.js";
import { Lists } from "../fixes/lists.js";
import { PhraseFinder } from "../fixes/phrases.js";
import { findSlips } from "../fixes/slips.js";
import { Improver } from "./improving.js";

let finder = null; // a promise: the lists are read when they are first needed
let improver = null;

const readFinder = () => (finder ??= readData("fixes").then((content) => new PhraseFinder(new Lists(content))));

answerCalls({
  // What to tell the recogniser before a recording, for each language: { ar: [phrase, …], … }.
  async expected({ languages, ownWords }) {
    const { lists } = await readFinder();
    const mine = ownWords.map(({ text }) => text);
    return Object.fromEntries(languages.map((language) => [language, expected(lists, language, mine)]));
  },

  // A new recording begins. Forgets the one before. `harakat` is the port of the page that adds them, or null.
  async start({ language, wantsFixes, harakat, ownWords }) {
    const phrases = wantsFixes ? await readFinder() : null;
    improver = new Improver({
      language,
      findFixes: phrases && ((words, spoken) => findAll(phrases, words, spoken, ownWords)),
      addHarakat: harakat && ((words) => askPage(harakat, words)),
    });
  },

  // The newest words of the recording; gives messages without ink.
  update: (state) => improver.update(state),
});

// Only the page can reach the program that adds harakat, because in the app it is outside the browser. The improver asks
// one question at a time.
function askPage(port, words) {
  return new Promise((resolve, reject) => {
    port.onmessage = ({ data: { marked, reason } }) => (marked ? resolve(marked) : reject(new Error(reason)));
    port.postMessage(words);
  });
}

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
