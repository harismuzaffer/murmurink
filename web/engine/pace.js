// How the recogniser shares its time, in seconds; `Pace` in browser/browser.patch explains each value.
//
// The stream reads each sound once and is cheap, but it writes a word only about 0.8 s after its end. So between its steps
// a "peek" asks what it would write if silence followed. Both guess wrongly now and then. Reading the last seconds again
// finds better words, but costs much more. So while somebody speaks mostly the newest words are read again, and
// everything that is still open only now and then and in pauses. docs/tickets/D2.md has the measurements.
const COMMON = {
  chunk: 0.32, // audio that the stream reads in one step
  peek: 0.16,
  peekStep: 0.64, // what the stream has not read yet, and silence up to this length
  context: 2, // of finished words, before those that are read again
  cap: 5, // of words that are read again
  turn: 5, // read in a pause, to tell whether the speaker has finished
  whole: 2, // between two readings of all open words
};
// From the least work to the most. `refresh`: between two readings; `rest`: after a reading, as a multiple of its time.
const LEVELS = [
  { ...COMMON, refresh: 1.5, rest: 2, short: 0 }, // always all open words
  { ...COMMON, refresh: 0.4, rest: 1, short: 1.5 },
  { ...COMMON, refresh: 0.24, rest: 0.6, short: 1.5 },
];
const COSTS_MORE = 1.3; // the work of each level compared with the one below
const MOST_BUSY = 0.75; // share of the time; a phone that works more than this gets warm, and then slow
const WINDOW = 8; // seconds of speech that are looked at
const AFTER_NEWS = 1; // seconds after a new word that still count as speech

// Chooses the level by the work that speech really takes on this device, now. Kept from one recording to the next.
export class Pacer {
  constructor() {
    this.level = LEVELS.length - 1;
    this.forget();
  }

  get pace() {
    return LEVELS[this.level];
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
    if (this.heard < WINDOW) return false;
    const busy = this.worked / this.heard;
    this.forget();
    const before = this.level;
    if (busy > MOST_BUSY) this.level = Math.max(0, this.level - 1);
    else if (busy * COSTS_MORE < MOST_BUSY) this.level = Math.min(LEVELS.length - 1, this.level + 1);
    return this.level !== before;
  }
}
