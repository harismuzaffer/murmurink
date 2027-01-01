// What the recogniser is told to expect: the phrases of the list, and the user's own words. A port of
// murmurink/fixes/expected.py; tests/engine/test_corrections.py compares the two.
import { length, split } from "../like-python.js";
import { simple } from "./letters.js";

const SHORTEST = 4; // letters of a single word; shorter ones are part of too many others
const ENGLISH_PARTS = new Set(["peace", "upon", "prophet"]); // of listed phrases; the list of ordinary words leaves them out
const NOT_ASCII = /[^\0-\x7f]/;

// Phrases for one language, and their unusual words, because people also say those alone. `ownWords` are texts; those in
// the letters of another language are left out: the recogniser could not write them well.
export function expected(lists, language, ownWords) {
  const mine = ownWords.filter((text) => !NOT_ASCII.test(text) === (language === "en"));
  const phrases = [...lists.phrasesOf(language).map(({ text }) => text), ...mine];
  const ordinary = lists.commonOf(language);
  const isUnusual = (word) => length(word) >= SHORTEST && !ordinary.has(simple(word)) && !ENGLISH_PARTS.has(simple(word));
  return [...new Set([...phrases, ...phrases.flatMap(split).filter(isUnusual)])];
}
