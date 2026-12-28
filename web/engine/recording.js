// One recording: audio in, transcripts out. A port of TinySession in khatt/speech/tinyasr.py.
import { Settler } from "./settling.js";

export const SAMPLE_RATE = 16000;

export class Recording {
  constructor(engine, language) {
    this.session = engine.open(language);
    this.settler = new Settler();
    this.committed = []; // TinyASR never changes these again
    this.live = [];
    this.samples = 0;
    this.last = "";
  }

  // Take float samples; return the new transcript, or null if no word changed.
  // Give it all waiting audio in one call: a backlog fed in small pieces makes the engine fall behind.
  feed(samples) {
    this.samples += samples.length;
    this.apply(this.session.push(samples));
    // Even without news from TinyASR, passing time can settle or reveal a word.
    const words = [...this.committed, ...this.live];
    const transcript = this.settler.update(this.samples / SAMPLE_RATE, words, this.committed.length);
    const text = JSON.stringify(transcript);
    if (text === this.last) return null;
    this.last = text;
    return transcript;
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
      } else if (event.type === "partial") {
        this.live = words;
      }
    }
  }
}
