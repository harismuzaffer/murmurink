// Which words get their harakat when, while somebody speaks. A port of add_harakat and ready in
// murmurink/server/dictation.py, without the fixes; tests/engine/ compares the two: change both together.
//
// Words are read with their whole sentence so far, because that gives far better harakat. So words of this sentence
// may get other marks than before. Those are sent again only when a phrase ends or the speaker makes a pause, so that
// marks do not flicker. Words of earlier sentences never change.

const PHRASE_END = [".", "؟", "?", "!", "،", "؛", ":", "…"];
const SENTENCE_END = [".", "؟", "?", "!", "…"];
const WORDS_AHEAD = 2; // a word gets its harakat when this many words follow it, since its ending depends on them
const LONG_SENTENCE = 60; // words read together at most (and the new ones), so that harakat stay quick
const REST = 3; // after its work, times as long without any, unless a phrase ends: a phone must not get hot for marks

export class SentenceHarakat {
  // `mark` takes words and gives the same words with harakat; `clock` gives milliseconds.
  constructor(mark, clock = () => performance.now()) {
    this.mark = mark;
    this.clock = clock;
    this.marked = []; // the words with harakat, as they were last sent
    this.sentence = 0; // where the words begin that are read together
    this.nextTime = 0;
  }

  // Takes the settled words and those after them that may still change. Returns the words to show with new marks,
  // as [{ id, text }] with the place of the word as its id; often none.
  add(settled, newest) {
    const ready = countReady(settled, newest.length);
    const done = this.marked.length;
    if (done >= ready) return [];
    const isPhrase = !newest.length || settled.slice(done, ready).some((word) => endsWith(word, PHRASE_END));
    const began = this.clock();
    if (!isPhrase && began < this.nextTime) return []; // more words will come, or a pause
    for (let i = done; i > this.sentence; i--) {
      if (endsWith(settled[i - 1], SENTENCE_END)) this.sentence = i; // the last one, since the loop then ends
    }
    if (done - this.sentence >= LONG_SENTENCE) this.sentence = done;
    const texts = this.mark([...settled.slice(this.sentence), ...newest]);
    const ended = this.clock();
    this.nextTime = ended + REST * (ended - began);
    const changed = [];
    for (let id = this.sentence; id < ready; id++) {
      const isNew = id >= done;
      const text = isNew || isPhrase ? texts[id - this.sentence] : this.marked[id];
      if (isNew || text !== this.marked[id]) changed.push({ id, text });
      this.marked[id] = text;
    }
    return changed;
  }
}

function countReady(settled, newer) {
  if (!newer) return settled.length; // the speaker makes a pause, or is done
  const ready = Math.max(0, settled.length + Math.min(0, newer - WORDS_AHEAD));
  for (let i = settled.length; i > ready; i--) {
    if (endsWith(settled[i - 1], PHRASE_END)) return i;
  }
  return ready;
}

const endsWith = (word, marks) => marks.some((mark) => word.endsWith(mark));
