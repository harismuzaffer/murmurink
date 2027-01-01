// Adds harakat to Arabic words. A port of murmurink/harakat/vowels.py and of the outer part of network.py; the network itself
// is WebAssembly (browser/harakat). Only marks are ever inserted: no letter can change.
// tests/engine/ compares the two: change both together.

const [FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN] = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652";
const HARAKAT = new Set([FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN]);
const TATWEEL = "\u0640";
// Letters that can carry a mark, the Farsi ya and kaf and the alef of connection included.
const LETTERS = new Set("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱیک");
const SENTENCE_END = [".", "!", "?", "؟", "…"];
const LONGEST = 600; // characters read at once

// The order of the model's answers. 0 stands for anything that is not a letter, 1 for a letter without a mark.
const MARKS = [
  "", "", FATHA, DAMMA, KASRA, SUKUN, SHADDA, SHADDA + FATHA, SHADDA + DAMMA, SHADDA + KASRA,
  FATHATAN, DAMMATAN, KASRATAN, SHADDA + FATHATAN, SHADDA + DAMMATAN, SHADDA + KASRATAN,
];
const SAME = { "ٱ": "ا", "ی": "ي", "ک": "ك", "ہ": "ه" }; // letters that the model knows in one form only
const UNKNOWN = 1;

export class Vowels {
  // `program` is a WebAssembly.Module, `weights` the bytes of its model, `numbers` the number of each character.
  static async load(program, weights, numbers) {
    const vowels = new Vowels();
    vowels.exports = (await WebAssembly.instantiate(program)).exports;
    vowels.numbers = numbers;
    const address = vowels.put(weights);
    vowels.network = vowels.exports.harakat_load(address, weights.length / 2);
    vowels.exports.khatt_free(address, weights.length);
    if (!vowels.network) throw new Error("the harakat model does not fit its program");
    return vowels;
  }

  // The same words with harakat. Marks that are already there stay as they are.
  add(words) {
    return splitSentences(words).flatMap((sentence) => {
      const bare = sentence.map((word) => characters(word).filter((c) => !HARAKAT.has(c) && c !== TATWEEL));
      const marks = this.choose(bare.flatMap((letters, index) => (index ? [" ", ...letters] : letters)));
      let start = 0;
      return sentence.map((word, index) => {
        const end = start + bare[index].length;
        const marked = addMarks(characters(word), marks.slice(start, end));
        start = end + 1;
        return marked;
      });
    });
  }

  // The marks for each character of a text without any.
  choose(text) {
    if (!text.length) return [];
    const address = this.put(Uint8Array.from(text, (c) => this.numbers[SAME[c] ?? c] ?? UNKNOWN));
    this.exports.harakat_marks(this.network, address, text.length);
    const marks = Array.from(new Uint8Array(this.exports.memory.buffer, address, text.length), (mark) => MARKS[mark]);
    this.exports.khatt_free(address, text.length);
    return marks;
  }

  put(bytes) {
    const address = this.exports.khatt_alloc(bytes.length) >>> 0;
    if (!address) throw new Error("no memory left");
    new Uint8Array(this.exports.memory.buffer, address, bytes.length).set(bytes);
    return address;
  }
}

// Whole characters, as Python counts them: some rare ones take two places in a JavaScript text.
const characters = (word) => Array.from(word);

// Sentences, because word endings depend on the whole sentence and on nothing outside it.
function splitSentences(words) {
  const sentences = [];
  let [sentence, length] = [[], 0];
  const end = () => {
    if (sentence.length) sentences.push(sentence);
    [sentence, length] = [[], 0];
  };
  for (const word of words) {
    const size = characters(word).length;
    if (length + size > LONGEST) end();
    sentence.push(word);
    length += size + 1;
    if (SENTENCE_END.some((mark) => word.endsWith(mark))) end();
  }
  end();
  return sentences;
}

// Insert marks behind the letters of a word.
function addMarks(word, marks) {
  let [result, next] = ["", 0];
  for (let i = 0, end; i < word.length; i = end) {
    end = i + 1;
    while (end < word.length && HARAKAT.has(word[end])) end++;
    let written = word.slice(i + 1, end).join("");
    let choice = HARAKAT.has(word[i]) || word[i] === TATWEEL ? "" : marks[next++] ?? "";
    if (LETTERS.has(word[i])) {
      const following = word.slice(end, end + 2).join("");
      if (choice.includes(FATHATAN) && (following === "ا" + FATHATAN || following === "ى" + FATHATAN)) {
        choice = choice.replace(FATHATAN, FATHA); // the writer puts this tanwin on the alef: one is enough
      }
      written = combine(written, choice);
    }
    result += word[i] + written;
  }
  return result;
}

// The marks of one letter. Marks that are already there always stay; a shadda or its vowel may be added.
function combine(written, choice) {
  const marks = new Set(choice);
  const there = new Set(written);
  if (written === SHADDA) {
    marks.delete(SUKUN);
    marks.add(SHADDA);
  } else if (![...there].every((mark) => marks.has(mark))) {
    return written;
  }
  if (there.size === marks.size) return written;
  // Vowel before shadda is the order of Unicode's normal form, so normalising never changes the text.
  return [...marks].sort().join("");
}
