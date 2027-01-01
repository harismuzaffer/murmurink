// Decide which recognised words to show, and which will never change again.
//
// A port of murmurink/speech/settling.py, line by line; the reasons for the rules and their numbers are there.
// tests/engine/ compares the two: change both together.

const SHOW_AFTER = 0.14;
const SETTLE_AFTER = 1.0;
export const PAUSE_AFTER = 1.2;
export const PAUSE_OVERLAP = 0.5; // a word that starts so soon before a pause is noticed may already be a new one
const SAME_WORD_WITHIN = 0.6; // seconds a word's time may move between two passes
const MARKS = new Set(".،؟!؛:…\"'«»,?;");
const GUESSED_END = new Set(".،…");

// A word is { text, start, end } with times in seconds.
// A transcript is { settled: [text], newest: [text], times: [[start, end] of the settled words] }.
export class Settler {
  constructor() {
    this.settled = [];
    this.times = []; // when the settled words were spoken
    this.settledUntil = 0; // when the last settled word was spoken
    this.silentUntil = 0; // up to here a pause has settled everything
    this.keys = [];
    this.since = []; // when each open word took its present form
    this.firstRead = []; // the reading that first wrote it in this form; null: only the stream has written it
    this.shown = []; // open words on screen
  }

  // Take all of the recogniser's words so far; the first `committed` are final.
  // `read`, when readings are rare: { words: how many of the words the last reading wrote, count: readings so far }.
  // Then a word settles only after two readings agreed on it. Without `read`, time alone decides, as in Python.
  update(now, words, committed = 0, read = null) {
    return this.transcript(this.advance(now, words, committed, read));
  }

  // As `update`, but gives only the newest words. Words that settled long ago may be missing in `words`.
  advance(now, words, committed = 0, read = null) {
    const fresh = this.openWords(words);
    this.read = read;
    this.noteChanges(now, fresh, words.length - fresh.length);
    const final = committed - (words.length - fresh.length);
    let count = 0;
    while (count < fresh.length && (count < final || this.isSteady(now, count, fresh.length))) count++;
    if (final < count && count === fresh.length) this.silentUntil = now - PAUSE_OVERLAP;
    this.settle(fresh.slice(0, count));
    return this.visible(now, fresh.slice(count));
  }

  // The recording is over: settle whatever is left.
  finish(words) {
    this.settle(this.openWords(words));
    this.shown = [];
    return this.transcript([]);
  }

  transcript(newest) {
    return { settled: [...this.settled], newest, times: [...this.times] };
  }

  // Whether an earlier transcript is no longer true, now that these are the newest words. Settled words never change.
  differs({ settled, newest: before }, newest) {
    return settled.length !== this.settled.length || !isSameList(before, newest);
  }

  // The words after the settled ones.
  openWords(words) {
    return this.afterSettled(words).filter((word) => word.end >= this.silentUntil);
  }

  afterSettled(words) {
    if (!this.settled.length) return words;
    const last = bare(this.settled.at(-1));
    const distance = (word) => Math.abs(word.end - this.settledUntil);
    let nearest = -1;
    words.forEach((word, index) => {
      if (distance(word) >= SAME_WORD_WITHIN || bare(word.text) !== last) return;
      if (nearest < 0 || distance(word) < distance(words[nearest])) nearest = index;
    });
    if (nearest >= 0) return words.slice(nearest + 1);
    let first = words.length;
    while (first && (words[first - 1].start + words[first - 1].end) / 2 > this.settledUntil) first--;
    return words.slice(first);
  }

  noteChanges(now, fresh, before) {
    // The recogniser moves its full stop to the newest word each time, so marks do not count as changes.
    const keys = fresh.map((word) => bare(word.text));
    // A word may move by one place when a correction adds or removes another.
    const places = keys.map((key, index) => [index, index - 1, index + 1].find((i) => this.keys[i] === key));
    this.since = places.map((place) => (place === undefined ? now : this.since[place]));
    this.firstRead = places.map((place, index) => {
      const isRead = this.read && before + index < this.read.words;
      return this.firstRead[place] ?? (isRead ? this.read.count : null);
    });
    this.keys = keys;
  }

  isSteady(now, index, total) {
    if (this.read && (this.firstRead[index] === null || this.firstRead[index] === this.read.count)) return false;
    const isLast = index === total - 1;
    return now - this.since[index] >= (isLast ? PAUSE_AFTER : SETTLE_AFTER);
  }

  settle(words) {
    if (!words.length) return;
    for (const word of words) {
      this.settled.push(word.text);
      this.times.push([word.start, word.end]);
    }
    this.settledUntil = words.at(-1).end;
    this.keys = this.keys.slice(words.length);
    this.since = this.since.slice(words.length);
    this.firstRead = this.firstRead.slice(words.length);
    this.shown = this.shown.slice(words.length);
  }

  visible(now, words) {
    let steady = words.length;
    while (steady && now - this.since[steady - 1] < SHOW_AFTER) {
      const isNew = steady > this.shown.length;
      const isFollowed = steady < words.length;
      if (isNew && isFollowed) break;
      steady--;
    }
    // Where an older guess is already on screen, it stays until its replacement is steady.
    const visible = [...words.slice(0, steady).map((word) => word.text), ...this.shown.slice(steady, words.length)];
    // A full stop on the newest word is nearly always a guess.
    if (visible.length) visible.push(withoutEnd(visible.pop()));
    this.shown = visible;
    return [...visible];
  }
}

export const isSameList = (a, b) => a.length === b.length && a.every((one, index) => one === b[index]);

// The word without marks around it.
function bare(text) {
  let start = 0;
  let end = text.length;
  while (start < end && MARKS.has(text[start])) start++;
  while (end > start && MARKS.has(text[end - 1])) end--;
  return text.slice(start, end);
}

function withoutEnd(text) {
  let end = text.length;
  while (end && GUESSED_END.has(text[end - 1])) end--;
  return text.slice(0, end) || text;
}
