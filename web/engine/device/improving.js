// Follows the settled words of a recording at a distance: looks for fixes, then adds harakat to the words as they stand
// after the sure ones. A port of `improve` and what it calls in khatt/server/dictation.py, where the reasons are.
// tests/engine/test_corrections.py compares the two on made-up recordings: change both together.

const VARIANTS = 4; // different drawings of a repeated word
const PHRASE_END = [".", "؟", "?", "!", "،", "؛", ":", "…"];
const SENTENCE_END = [".", "؟", "?", "!", "…"];
const WORDS_AHEAD = 2; // a word gets its harakat when this many words follow it, since its ending depends on them
const REST = 10; // while words are arriving, harakat rest this many times as long as they took: speech goes first
const LONG_SENTENCE = 60; // words read together at most (and the new ones), so that harakat stay quick
const FIX_CONTEXT = 20; // earlier words that are searched again together with the new ones

const endsWith = (word, marks) => marks.some((mark) => word.text.endsWith(mark));
const isSameWord = (a, b) => a.id === b.id && a.part === b.part && a.text === b.text && a.seed === b.seed;

export class Improver {
  // `findFixes(words)` takes [{ text, start, end }] and gives fixes, `addHarakat(words)` texts with harakat; either is
  // null if it is not wanted. `clock` gives milliseconds.
  constructor({ findFixes, addHarakat, clock = () => performance.now() }) {
    this.findFixes = findFixes;
    this.addHarakat = addHarakat;
    this.clock = clock;
    this.searched = 0; // settled words that were searched for fixes
    this.fixes = []; // sent ones, counted in the words of the whole recording
    this.marked = []; // { word, text }: words that were sent with harakat, and those
    this.nextHarakat = 0; // the time until which they rest
    this.sentence = 0; // where the words begin that are read together for harakat
  }

  // Takes the newest state of a recording. `times` are [start, end] of the settled words, `isBehind` says that speech waits
  // to be recognised. Returns the messages to send, with the `seed` of each word where the page needs `ink`.
  update({ settled, newest, times, isBehind = false }) {
    const messages = [];
    if (this.findFixes && settled.length > this.searched) {
      messages.push(...this.newFixes(settled, times));
      this.searched = settled.length;
    }
    if (this.addHarakat) {
      const words = this.newHarakat(this.written(settled), newest, isBehind);
      if (words.length) messages.push({ type: "harakat", from: words[0].id, words });
    }
    return messages;
  }

  newFixes(settled, times) {
    if (times.length < settled.length) return []; // nobody says when the words were spoken
    const first = Math.max(0, this.searched - FIX_CONTEXT);
    const words = settled.slice(first).map((text, i) => ({ text, start: times[first + i][0], end: times[first + i][1] }));
    const messages = [];
    for (const found of this.findFixes(words)) {
      const fix = { ...found, start: first + found.start, stop: first + found.stop };
      if (this.fixes.some((sent) => fix.start < sent.stop && sent.start < fix.stop)) continue;
      this.fixes.push(fix);
      const parts = fix.text.split(" ").filter(Boolean).map((text, i) => ({ text, seed: i % VARIANTS }));
      messages.push({ type: "fix", from: fix.start, to: fix.stop, text: fix.text, sure: fix.isSure, reason: fix.reason, words: parts });
    }
    return messages;
  }

  // The settled words after the sure fixes: { id, part, text, seed }. `part` is null for a word that was not fixed.
  written(settled) {
    const fixes = new Map(this.fixes.filter(({ isSure }) => isSure).map((fix) => [fix.start, fix]));
    const seen = new Map();
    const written = [];
    for (let index = 0, stop; index < settled.length; index = stop) {
      const fix = fixes.get(index);
      stop = fix ? fix.stop : index + 1;
      if (fix) {
        written.push(...fix.text.split(" ").filter(Boolean).map((text, part) => ({ id: index, part, text, seed: part % VARIANTS })));
      } else {
        // The same seed as without harakat, so that the word keeps its form.
        written.push({ id: index, part: null, text: settled[index], seed: (seen.get(settled[index]) ?? 0) % VARIANTS });
      }
      for (const text of settled.slice(index, stop)) seen.set(text, (seen.get(text) ?? 0) + 1);
    }
    return written;
  }

  newHarakat(written, newest, isBehind) {
    const ready = countReady(written, newest.length);
    let done = 0; // words that stand as they did last time
    while (done < Math.min(ready, this.marked.length) && isSameWord(this.marked[done].word, written[done])) done++;
    if (done === ready) return [];
    const isPhrase = !newest.length || written.slice(done, ready).some((word) => endsWith(word, PHRASE_END));
    const began = this.clock();
    if (!isPhrase && (began < this.nextHarakat || isBehind)) return []; // more words will come, or a pause
    let end = done;
    while (end && !endsWith(written[end - 1], SENTENCE_END)) end--;
    this.sentence = done < this.marked.length ? end : Math.max(this.sentence, end); // less words stand after a late fix
    if (done - this.sentence >= LONG_SENTENCE) this.sentence = done;
    const texts = this.readHarakat([...written.slice(this.sentence).map(({ text }) => text), ...newest]);
    if (!texts) {
      // They simply stay without.
      this.marked.splice(done, Infinity, ...written.slice(done, ready).map((word) => ({ word, text: word.text })));
      return [];
    }
    const ended = this.clock();
    this.nextHarakat = ended + REST * (ended - began);
    const sent = (word) => this.marked.find((old) => isSameWord(old.word, word))?.text;
    const fresh = written.slice(this.sentence, ready).map((word, i) => {
      const before = sent(word);
      return { word, text: isPhrase ? texts[i] : before ?? texts[i], before };
    });
    this.marked.splice(this.sentence, Infinity, ...fresh.map(({ word, text }) => ({ word, text })));
    return fresh.filter(({ text, before }) => text !== before).map(({ word: { id, part, seed }, text }) =>
      (part === null ? { id, text, seed } : { id, part, text, seed }));
  }

  readHarakat(words) {
    try {
      return this.addHarakat(words);
    } catch (error) {
      console.error("Harakat could not be added", error);
      return null;
    }
  }
}

// How many words can get their harakat, when `newer` words come after them that may still change.
function countReady(written, newer) {
  if (!newer) return written.length; // the speaker makes a pause, or is done
  const ready = Math.max(0, written.length + Math.min(0, newer - WORDS_AHEAD));
  for (let i = written.length; i > ready; i--) if (endsWith(written[i - 1], PHRASE_END)) return i;
  return ready;
}
