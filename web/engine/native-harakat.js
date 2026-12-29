// Harakat from the native engine. Which letters get which marks is decided by vowels.js, as in the browser; only its
// network is native. vowels.js wants the network's answer at once, and a native answer takes a moment. So the words go
// through it twice: the first time shows what it asks, the second time the answers are there.
import { Vowels } from "./vowels.js";

const LONGEST_WORD = 60; // as in device/words-worker.js: one endless "word" would keep the model busy for minutes
const PLACE = 16; // in the memory below; anything but 0, which means "no memory left"
const MOST = 1 << 16; // characters; vowels.js asks about at most 600 and one word

export class NativeHarakat {
  constructor(bridge) {
    this.bridge = bridge;
    this.numbers = null; // a promise of the number of each character
  }

  // The same words with harakat.
  async add(words) {
    this.numbers ??= this.bridge.ask("load-harakat").catch((error) => {
      this.numbers = null; // so that the next call tries again
      throw error;
    });
    const vowels = new AskingVowels(await this.numbers);
    const short = words.filter(isShort);
    vowels.add(short);
    if (vowels.questions.length) vowels.answer(await this.bridge.ask("marks", { texts: vowels.questions }));
    const marked = vowels.add(short);
    let next = 0;
    return words.map((word) => (isShort(word) ? marked[next++] : word));
  }
}

const isShort = (word) => Array.from(word).length <= LONGEST_WORD;

// Vowels with the four functions of its WebAssembly program replaced.
class AskingVowels extends Vowels {
  constructor(numbers) {
    super();
    this.numbers = numbers;
    this.questions = []; // lists of characters, in the order in which they are asked
    this.answers = null;
    const memory = { buffer: new ArrayBuffer(PLACE + MOST) };
    this.exports = {
      memory, khatt_alloc: (size) => (size <= MOST ? PLACE : 0), khatt_free: () => {},
      harakat_marks: (_network, place, count) => {
        const text = new Uint8Array(memory.buffer, place, count);
        if (this.answers) text.set(this.answers.shift());
        else this.questions.push([...text]);
      },
    };
  }

  answer(answers) {
    this.answers = [...answers];
  }
}
