// The corrections in Node, as web/engine/device/words-worker.js uses them.
//   corrections.mjs find       stdin [{ words: [[text, start, end]], language, own }]   -> [[phrases, slips], …]
//   corrections.mjs expected   stdin [[language, [own word, …]], …]
//   corrections.mjs improve    stdin [{ language, own, states: [{ settled, newest, times, languages, isBehind }] }] -> messages per state
//   corrections.mjs clean      stdin [own words, …] -> the cleaned list, or the code of the problem
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { Improver } from "../../web/engine/device/improving.js";
import { expected } from "../../web/engine/fixes/expected.js";
import { Lists } from "../../web/engine/fixes/lists.js";
import { PhraseFinder } from "../../web/engine/fixes/phrases.js";
import { findSlips } from "../../web/engine/fixes/slips.js";
import { cleanWords } from "../../web/engine/store/saved.js";

const lists = new Lists(JSON.parse(gunzipSync(readFileSync(new URL("../../web/engine/data/fixes.bin", import.meta.url)))));
const finder = new PhraseFinder(lists);

const modes = {
  find: ({ words, language, own }) => {
    const heard = words.map(([text, start, end]) => ({ text, start, end }));
    return [finder.find(heard, language, own), findSlips(lists, heard, language)];
  },
  expected: ([language, own]) => expected(lists, language, own),
  improve: async ({ language, own, states }) => {
    const improver = new Improver({
      language,
      findFixes: (words, spoken) => [...finder.find(words, spoken, own), ...findSlips(lists, words, spoken)],
      // Marks a word with the number of words after it, so that every new reading shows.
      addHarakat: language === "ar" || states[0].languages ? (words) => words.map((word, index) => word + (words.length - index)) : null,
      clock: () => 0, // so that harakat never rest
    });
    const messages = [];
    for (const state of states) messages.push(await improver.update(state));
    return messages;
  },
  clean: (words) => {
    try {
      return cleanWords(words);
    } catch (problem) {
      return problem.code;
    }
  },
};

const work = modes[process.argv[2]];
console.log(JSON.stringify(await Promise.all(JSON.parse(readFileSync(0, "utf8")).map(work))));
