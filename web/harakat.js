// Harakat for words that are on the page already.
//
// They are asked for in parts, so that the first words have theirs soon, and what is in view comes first.
import { api } from "./backend.js";
import { isUrdu, plainText } from "./paper.js";

const PART = 40; // words
const MOST = 60; // a part may be longer, to end where a sentence ends
const CONTEXT = 8; // words before a part that starts inside a sentence, because harakat depend on them
const PHRASE_END = /[.،؛:؟!?]$/;

// `isFor(word)` limits it to some words; `isWanted()` tells between two parts whether to go on.
export async function addHarakat(paper, { isFor = () => true, isWanted = () => true } = {}) {
  const lines = paper.wordsByLine().filter((line) => !isUrdu(line)); // harakat are for Arabic only
  const parts = partsOf(lines).filter(({ words }) => words.some(isFor));
  for (const { words, context } of paper.inViewFirst(parts, ({ words: [first] }) => first)) {
    const marked = await api.addHarakat([...context, ...words].map(plainText));
    if (!isWanted()) return;
    paper.rewrite(words, marked.slice(context.length), (word, text) => isFor(word) && word.addHarakat(text));
  }
}

// All of them, or only those that Murmurink is known to have added since the page was opened.
export function removeHarakat(paper, { onlyAdded = false } = {}) {
  const words = paper.wordsByLine().filter((line) => !isUrdu(line)).flat().filter((word) => word.plain || !onlyAdded);
  paper.rewrite(words, words.map(plainText), (word, text) => Object.assign(word, { text, plain: null }));
}

// Short lines go together, long ones are cut.
function partsOf(lines) {
  const parts = [];
  for (const line of lines) {
    if (!line.length) continue;
    const last = parts.at(-1);
    if (last && last.words.length + line.length <= PART) {
      last.words.push(...line);
      continue;
    }
    for (let start = 0; start < line.length; ) {
      const end = endOfPart(line, start);
      const isInside = start > 0 && !PHRASE_END.test(line[start - 1].text);
      parts.push({ words: line.slice(start, end), context: isInside ? line.slice(Math.max(0, start - CONTEXT), start) : [] });
      start = end;
    }
  }
  return parts;
}

function endOfPart(line, start) {
  if (line.length - start <= MOST) return line.length;
  for (let end = start + MOST; end > start + PART / 2; end--) if (PHRASE_END.test(line[end - 1].text)) return end;
  return start + PART;
}
