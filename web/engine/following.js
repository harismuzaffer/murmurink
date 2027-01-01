// A recording that follows the speaker into another language: the part of murmurink/speech/noticing.py that says which words are
// shown and settled. What listens and decides is android/engine/rust/engine/src/following.rs, for the
// app and for the browser. tests/android/engine/ and tests/engine/ compare them with Python: change them together.
import { Recording } from "./recording.js";
import { PAUSE_AFTER, PAUSE_OVERLAP, Settler, isSameList } from "./settling.js";

// A Settler that also keeps the language of each word, and lets no word settle that ends after `hold`.
export class HoldingSettler extends Settler {
  constructor() {
    super();
    this.hold = Infinity;
    this.open = []; // the words after the settled ones
    this.languages = []; // of the settled words
  }

  // As in any Settler. `committed` words are final for the recogniser, but not if their language may be wrong.
  advance(now, words, committed = 0, read = null) {
    const before = this.silentUntil;
    const final = words.slice(0, committed).filter((word) => word.end < this.hold).length;
    const newest = super.advance(now, words, final, read);
    if (this.silentUntil > before) {
      // These words may have waited for the hold, not for the pause rule, and new ones may be on their way already.
      const last = this.settledUntil + PAUSE_AFTER - PAUSE_OVERLAP;
      this.silentUntil = Math.max(before, Math.min(this.silentUntil, last));
    }
    return newest;
  }

  differs(before, newest) {
    return super.differs(before, newest) || !isSameList(before.languages.slice(before.settled.length), this.languagesOf(newest));
  }

  // The newest words are the first open ones.
  languagesOf(newest) {
    return this.open.slice(0, newest.length).map((word) => word.language);
  }

  // What was shown of the words after `start` was in the wrong language: its replacement need not wait.
  readAgain(start) {
    this.shown.length = Math.min(this.shown.length, this.open.filter((word) => middle(word) < start).length);
  }

  transcript(newest) {
    return { ...super.transcript(newest), languages: [...this.languages, ...this.languagesOf(newest)] };
  }

  openWords(words) {
    this.open = super.openWords(words);
    return this.open;
  }

  isSteady(now, index, total) {
    return this.open[index].end < this.hold && super.isSteady(now, index, total);
  }

  settle(words) {
    super.settle(words);
    this.languages.push(...words.map((word) => word.language));
    this.open = this.open.slice(words.length);
  }
}

export class FollowingRecording extends Recording {
  constructor(engine, language, options) {
    super(engine, language, options);
    this.settler = new HoldingSettler();
    this.language = language; // the one in use
    this.start = 0; // the second from which it is read
  }

  // The second after which no word may settle yet; null if any may.
  holdAfter(second) {
    this.settler.hold = second ?? Infinity;
  }

  feed(samples) {
    return this.named(super.feed(samples));
  }

  finish() {
    return this.named(super.finish());
  }

  named(transcript) {
    return transcript && { ...transcript, language: this.language };
  }

  apply(events) {
    // The session of the browser tells it here; that of the app has sent it with its answer.
    if (this.session.hold !== undefined) this.holdAfter(this.session.hold);
    let next = 0;
    for (const [i, event] of events.entries()) {
      if (event.type !== "turn") continue;
      super.apply(events.slice(next, i).map((one) => this.placed(one)));
      this.goOver(event);
      next = i + 1;
    }
    super.apply(events.slice(next).map((one) => this.placed(one)));
  }

  // The phrase that began at `start` is read again in another language.
  goOver({ language, start }) {
    this.committed = [...this.committed, ...this.live].filter((word) => middle(word) < start);
    this.live = [];
    this.read = 0;
    this.language = language;
    this.start = start;
    this.settler.readAgain(start);
  }

  // An event with its words in the time of the whole recording, and their language.
  placed(event) {
    const place = (word) => ({ ...word, start: this.start + word.start, end: this.start + word.end, language: this.language });
    const lists = ["words", "open", "tail"].filter((name) => event[name]);
    return { ...event, ...Object.fromEntries(lists.map((name) => [name, event[name].map(place)])) };
  }
}

const middle = (word) => (word.start + word.end) / 2;
