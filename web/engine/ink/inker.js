// Draws words for the page, one at a time in a worker, and remembers recent ones: like murmurink/server/inker.py.
import { callWorker } from "../calls.js";

const REMEMBERED = 1500; // words, about 5 kB each

export class Inker {
  // `database` is the name of the storage with the handwritings.
  constructor(database) {
    this.database = database;
    this.worker = callWorker(new URL("./ink-worker.js", import.meta.url));
    this.drawn = new Map(); // finished words; the one used last comes last
    this.waiting = []; // jobs, the most urgent first
    this.isBusy = false;
  }

  // Get a handwriting ready before its first word. `files` are { profile, ink } of one that is not saved yet, for a preview:
  // it can then be drawn under any id that is not used by a saved one, until it is forgotten.
  open(handwriting, files) {
    if (files) this.forget(handwriting);
    return this.worker.ask("open", { handwriting, database: this.database, files });
  }

  // The language of these files, or an Error if they are no handwriting that can write.
  check(files) {
    return this.worker.ask("check", files);
  }

  // The ink of a word as in a `text` message, or null if a handwriting cannot write it. `isUrgent` goes before all others,
  // for words that were just spoken. A job is given up when its `signal` is aborted before it has begun.
  draw(handwriting, word, seed, { isUrgent = false, signal } = {}) {
    const key = JSON.stringify([handwriting, word, seed]);
    const known = this.drawn.get(key);
    if (known !== undefined) {
      this.drawn.delete(key);
      this.drawn.set(key, known);
      return Promise.resolve(known);
    }
    return new Promise((resolve, reject) => {
      const job = { key, order: { handwriting, database: this.database, word, seed }, isUrgent, signal, resolve, reject };
      const place = isUrgent ? this.waiting.findIndex((other) => !other.isUrgent) : -1;
      this.waiting.splice(place < 0 ? this.waiting.length : place, 0, job);
      this.work();
    });
  }

  // The worker gets one word at a time, so that an urgent one never waits behind a whole page.
  async work() {
    if (this.isBusy) return;
    this.isBusy = true;
    for (let job = this.waiting.shift(); job; job = this.waiting.shift()) {
      const { key, order, signal, resolve, reject } = job;
      if (signal?.aborted) {
        reject(signal.reason);
        continue;
      }
      try {
        const ink = this.drawn.get(key) ?? (await this.worker.ask("draw", order));
        this.keep(key, ink);
        resolve(ink);
      } catch (error) {
        reject(error);
      }
    }
    this.isBusy = false;
  }

  keep(key, ink) {
    this.drawn.set(key, ink);
    if (this.drawn.size > REMEMBERED) this.drawn.delete(this.drawn.keys().next().value);
  }

  // Drop a deleted handwriting.
  forget(handwriting) {
    for (const key of this.drawn.keys()) if (JSON.parse(key)[0] === handwriting) this.drawn.delete(key);
    return this.worker.ask("forget", { handwriting });
  }

  close() {
    this.worker.close();
  }
}
