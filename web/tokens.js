// The text of the page as a list of tokens: a Line starts each line, and the Words of that line follow it.
//
// The text itself has "\n" before every Line but the first and one space between two words, so a second
// space makes an empty word. That way every place in the text belongs to exactly one token.
// A word or line that the user changes becomes a new object; the untouched ones stay the same objects,
// which is how the page knows whose ink may stay (paper.js) and how a change is undone (history.js).

export class Line {
  constructor(title = false, element = null) {
    this.title = title;
    this.element = element ?? document.createElement("div");
    this.mark = document.createElement("span"); // stands on the baseline while the line is empty
    this.mark.className = "baseline-mark";
  }
}

export const isLine = (token) => token instanceof Line;
const TITLE = "# "; // how a title is written in plain text
const HARAKAT = /[\u064B-\u0652]/g;

export const withoutHarakat = (text) => text.replace(HARAKAT, "");

// --- Tokens and text

function separator(tokens, i) {
  if (i === 0) return "";
  if (isLine(tokens[i])) return "\n";
  return isLine(tokens[i - 1]) ? "" : " ";
}

export function valueOf(tokens) {
  return tokens.map((token, i) => separator(tokens, i) + (isLine(token) ? "" : token.text)).join("");
}

// Where each token starts and ends in that text.
export function placesOf(tokens) {
  const starts = [];
  const ends = [];
  let at = 0;
  tokens.forEach((token, i) => {
    at += separator(tokens, i).length;
    starts.push(at);
    if (!isLine(token)) at += token.text.length;
    ends.push(at);
  });
  return { starts, ends };
}

// The token that a place in the text belongs to: a word, or the Line itself if that line is empty.
export function tokenAt(tokens, places, offset) {
  let low = 0;
  let high = tokens.length - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (places.starts[middle] <= offset) low = middle;
    else high = middle - 1;
  }
  return low;
}

// The form that is saved and copied, without needless spaces.
export function toPlainText(tokens) {
  const lines = [];
  for (const token of tokens) {
    if (isLine(token)) lines.push({ title: token.title, words: [] });
    else if (token.text) lines.at(-1).words.push(token.text);
  }
  return lines.map(({ title, words }) => (title ? TITLE : "") + words.join(" ")).join("\n");
}

export function fromPlainText(text, makeWord) {
  return text.split("\n").flatMap((line) => {
    const title = line.startsWith(TITLE);
    const words = line.slice(title ? TITLE.length : 0).split(/\s+/).filter(Boolean);
    return [new Line(title), ...words.map(makeWord)];
  });
}

// A selected part. Titles are only marked when whole lines are copied, not for a few words of one.
export function copiedText(tokens, start, end) {
  const { starts } = placesOf(tokens);
  const text = valueOf(tokens);
  let copied = "";
  let from = start;
  if (text.slice(start, end).includes("\n")) {
    tokens.forEach((token, i) => {
      if (!isLine(token) || !token.title || starts[i] < start || starts[i] >= end) return;
      copied += text.slice(from, starts[i]) + TITLE;
      from = starts[i];
    });
  }
  return copied + text.slice(from, end);
}

// --- Changes by the user

// Replaces the text from `start` to `end`. Returns the new list, and the place after the inserted text.
export function splice(tokens, start, end, inserted, makeWord) {
  const places = placesOf(tokens);
  const text = valueOf(tokens);
  const parts = split(text.slice(0, start) + inserted + text.slice(end));
  const isSame = (token, part) => (isLine(token) ? part === null : part === token.text);
  // Everything before and after the change is kept, compared from both ends.
  let head = 0;
  const most = Math.min(tokens.length, parts.length);
  while (head < most && places.ends[head] <= start && isSame(tokens[head], parts[head])) head++;
  let tail = 0;
  const isBehind = (i) => places.starts[i] - (isLine(tokens[i]) ? 1 : 0) >= end;
  while (tail < most - head && isBehind(tokens.length - 1 - tail)
    && isSame(tokens.at(-1 - tail), parts.at(-1 - tail))) tail++;

  const removed = tokens.slice(head, tokens.length - tail);
  const added = parts.slice(head, parts.length - tail).map((part) => (part === null ? new Line() : makeWord(part)));
  const result = [...tokens.slice(0, head), ...added, ...tokens.slice(tokens.length - tail)];
  const owner = tokens.slice(0, head).findLastIndex(isLine); // the line in which the change starts
  const startsBlank = !text.slice(places.starts[owner], start).trim();
  carryTitles(result, owner, head + added.length, removed.filter(isLine), startsBlank);
  return readTitleMarks(result, owner, head + added.length, start + inserted.length);
}

// The tokens of a text: null for a line, otherwise the word.
function split(text) {
  return text.split("\n").flatMap((line) => (line ? [null, ...line.split(" ")] : [null]));
}

function setTitle(tokens, i, title) {
  if (tokens[i].title !== title) tokens[i] = new Line(title, tokens[i].element);
}

function hasWords(tokens, line) {
  for (let i = line + 1; i < tokens.length && !isLine(tokens[i]); i++) if (tokens[i].text) return true;
  return false;
}

// A title stays with its words when lines are split or joined.
function carryTitles(tokens, owner, behind, removedLines, startsBlank) {
  const source = removedLines.at(-1) ?? tokens[owner]; // the line that the words after the change were in
  const last = tokens.slice(0, behind).findLastIndex(isLine);
  if (last > owner) {
    const wasTitle = source.title && hasWords(tokens, last); // Enter at the end of a title starts normal text
    setTitle(tokens, last, wasTitle);
    if (wasTitle && startsBlank && !hasWords(tokens, owner)) setTitle(tokens, owner, false);
  } else if (removedLines.length && startsBlank) {
    setTitle(tokens, owner, source.title);
  }
}

// "# " at the start of a changed line makes it a title, whether it was typed or pasted.
function readTitleMarks(tokens, from, to, caret) {
  for (let i = Math.min(to, tokens.length) - 1; i >= from; i--) {
    if (!isLine(tokens[i]) || !isWordAt(tokens, i + 2) || !isWordAt(tokens, i + 1) || tokens[i + 1].text !== "#") continue;
    const start = placesOf(tokens).starts[i];
    setTitle(tokens, i, true);
    const isAlone = !tokens[i + 2].text && !isWordAt(tokens, i + 3);
    tokens.splice(i + 1, isAlone ? 2 : 1);
    caret -= Math.min(TITLE.length, Math.max(0, caret - start));
  }
  return { tokens, caret };
}

const isWordAt = (tokens, i) => i < tokens.length && !isLine(tokens[i]);
