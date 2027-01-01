// The phrases and ordinary words that both finders use, from data/fixes.bin: the files of murmurink/fixes, packed by
// browser/build_page_data.py. The form of phrases.txt is explained in that file.
import { simple } from "./letters.js";

const KINDS = ["fine", "also", "heard", "maybe"];

export class Lists {
  constructor({ phrases, commonWords }) {
    this.phrases = readPhrases(phrases);
    this.common = readCommonWords(commonWords);
  }

  phrasesOf(language) {
    return this.phrases.get(language) ?? [];
  }

  commonOf(language) {
    return this.common.get(language) ?? new Set();
  }
}

// Something to recognise: { text, fine, also, heard, maybe, bySound, reason }. All spellings but `text` are lower case
// and without marks. `fine` are left as they are, `also` and `heard` are changed to `text`, `maybe` can also be meant.
export function makePhrase(text, { fine = [], also = [], heard = [], maybe = [] }, { bySound = true, reason = "phrase" } = {}) {
  const [allFine, allAlso, allHeard, allMaybe] = [[text, ...fine], also, heard, maybe].map((list) => list.map(simple).filter(Boolean));
  return { text, fine: allFine, also: allAlso, heard: allHeard, maybe: allMaybe, bySound, reason };
}

function readPhrases(content) {
  const phrases = new Map(["ar", "en", "ur"].map((language) => [language, []]));
  let language = "";
  content.split("\n").forEach((written, number) => {
    const line = written.split("#")[0].trim();
    if (!line) return;
    if (line.startsWith("[")) {
      language = line.slice(1, -1);
      return;
    }
    const [text, ...notes] = line.split("|").map((part) => part.trim());
    const spellings = {};
    for (const note of notes.filter((note) => note !== "exact")) {
      const [kind, ...values] = note.split(":");
      if (!KINDS.includes(kind)) throw new Error(`phrases.txt, line ${number + 1}: ${kind} is not one of ${KINDS}`);
      spellings[kind] = values.join(":").split(",").map((value) => value.trim());
    }
    phrases.get(language).push(makePhrase(text, spellings, { bySound: !notes.includes("exact") }));
  });
  return phrases;
}

// One line per language, the code first.
function readCommonWords(content) {
  const lines = content.split("\n").filter((line) => line && !line.startsWith("#"));
  return new Map(lines.map((line) => {
    const [language, ...words] = line.trim().split(/\s+/);
    return [language, new Set(words)];
  }));
}

