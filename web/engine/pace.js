// How the recogniser shares its time, in seconds; `Pace` in browser/browser.patch explains each value.
//
// The stream reads each sound once and is cheap, but it writes a word only about 0.8 s after its end. So between its steps
// a "peek" asks what it would write if silence followed. Both guess wrongly now and then. Reading the last seconds again
// finds better words, but costs much more. So while somebody speaks mostly the newest words are read again, and
// everything that is still open only now and then and in pauses. docs/tickets/D2.md has the measurements.
export const COMMON = {
  chunk: 0.32, // audio that the stream reads in one step
  peek: 0.16,
  peekStep: 0.64, // what the stream has not read yet, and silence up to this length
  context: 2, // of finished words, before those that are read again
  cap: 5, // of words that are read again
  turn: 5, // read in a pause, to tell whether the speaker has finished
  whole: 2, // between two readings of all open words
};
// From the least work to the most. `refresh`: between two readings; `rest`: after a reading, as a multiple of its time;
// `work`: how much a level works, compared with the lowest.
export const LEVELS = [
  { ...COMMON, refresh: 1.5, rest: 2, short: 0, work: 1 }, // always all open words
  { ...COMMON, refresh: 0.4, rest: 1, short: 1.5, work: 1.3 },
  { ...COMMON, refresh: 0.24, rest: 0.6, short: 1.5, work: 1.69 },
];
export const MOST_BUSY = 0.75; // share of the time; a phone that works more than this gets warm, and then slow
export const WINDOW = 8; // seconds of speech that are looked at
export const CALM = 1; // so many windows in a row must leave room for a higher level
export const AFTER_NEWS = 1; // seconds after a new word that still count as speech

// Chooses the level by the work that speech really takes on this device, now. Kept from one recording to the next.
export class Pacer {
  constructor({ levels = LEVELS, mostBusy = MOST_BUSY, window = WINDOW, calm = CALM } = {}) {
    this.levels = levels;
    this.mostBusy = mostBusy;
    this.window = window;
    this.calm = calm;
    this.fits = 0; // windows in a row in which the next level would have fitted
    this.level = levels.length - 1;
    this.forget();
  }

  get pace() {
    return this.levels[this.level];
  }

  forget() {
    this.heard = 0;
    this.worked = 0;
  }

  // After each step: seconds of audio, seconds of work, and seconds since a word was new. True if the pace has changed.
  note(heard, worked, sinceNews) {
    if (sinceNews > AFTER_NEWS) return false; // silence is cheap and says nothing about speech
    this.heard += heard;
    this.worked += worked;
    if (this.heard < this.window) return false;
    const busy = this.worked / this.heard;
    this.forget();
    const before = this.level;
    this.fits = this.hasRoom(busy) ? this.fits + 1 : 0;
    if (busy > this.mostBusy) this.level = Math.max(0, this.level - 1);
    else if (this.fits >= this.calm) this.level++;
    if (this.level !== before) this.fits = 0;
    return this.level !== before;
  }

  // Whether the next level would not be too much work either.
  hasRoom(busy) {
    const next = this.levels[this.level + 1];
    return next !== undefined && busy * (next.work / this.pace.work) < this.mostBusy;
  }
}
