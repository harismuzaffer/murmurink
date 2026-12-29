// One recording: audio in, transcripts out. A port of TinySession in khatt/speech/tinyasr.py.
import { Pacer } from "./pace.js";
import { Settler } from "./settling.js";

export const SAMPLE_RATE = 16000;

export class Recording {
  // `expected`: phrases that are likely to be said. `pacer` chooses the pace; null gives the pace of the server.
  constructor(engine, language, { expected = [], pacer = new Pacer(), clock = () => performance.now() / 1000 } = {}) {
    this.session = engine.open(language, { expected, pace: pacer?.pace });
    this.pacer = pacer;
    this.clock = clock; // seconds
    this.newsAt = -Infinity; // seconds of audio at the last new word
    this.settler = new Settler();
    this.committed = []; // TinyASR never changes these again
    this.live = [];
    this.read = 0; // how many of the live words come from a reading, not from the stream
    this.samples = 0;
    this.last = "";
  }

  // Take float samples; return the new transcript, or null if no word changed.
  // Give it all waiting audio in one call: a backlog fed in small pieces makes the engine fall behind.
  feed(samples) {
    this.samples += samples.length;
    const began = this.clock();
    this.apply(this.session.push(samples));
    const worked = this.clock() - began;
    // Even without news from TinyASR, passing time can settle or reveal a word.
    const words = [...this.committed, ...this.live];
    const read = this.pacer ? { words: this.committed.length + this.read, count: this.readings } : null;
    const transcript = this.settler.update(this.samples / SAMPLE_RATE, words, this.committed.length, read);
    const text = JSON.stringify(transcript);
    const isNews = text !== this.last;
    this.last = text;
    this.keepPace(samples.length / SAMPLE_RATE, worked, isNews);
    return isNews ? transcript : null;
  }

  keepPace(heard, worked, isNews) {
    const now = this.samples / SAMPLE_RATE;
    if (isNews) this.newsAt = now;
    if (this.pacer?.note(heard, worked, now - this.newsAt)) this.session.setPace(this.pacer.pace);
  }

  // How often the last seconds have been read again so far.
  get readings() {
    return this.session.readings;
  }

  // End the recording and settle every word.
  finish() {
    this.apply(this.session.finish());
    this.free();
    return this.settler.finish([...this.committed, ...this.live]);
  }

  free() {
    this.session.free();
  }

  apply(events) {
    for (const event of events) {
      // A commit has "words"; a partial has "open" (read again) and "tail" (first guess).
      const words = [...(event.words ?? []), ...(event.open ?? []), ...(event.tail ?? [])];
      if (event.type === "commit") {
        this.committed.push(...words);
        this.live = [];
        this.read = 0;
      } else if (event.type === "partial") {
        this.live = words;
        this.read = event.open.length;
      }
    }
  }
}
