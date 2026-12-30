// Draws words in a thread of its own, so that neither speech nor the page ever waits for it. It reads the handwritings
// from the browser's storage itself. inker.js talks to it.
import { answerCalls } from "../calls.js";
import { readData } from "../data.js";
import { readProfile } from "../store/profile.js";
import { Saved } from "../store/saved.js";
import { Problem } from "../../problem.js";
import { BaseLetters } from "./base-letters.js";
import { EnglishWriter } from "./english.js";
import { toPng } from "./png.js";
import { Writer } from "./writer.js";

const MOST_WRITERS = 3; // handwritings held ready, one for each language; one takes 5 to 10 MB
// Words that every handwriting can write. The first word takes much longer than all others, so it should not be one of the user's.
const ARABIC_WORDS = ["مُحَمَّدٌ", "سَلَامٌ", "محمد", "٢٠٢٦،", "الشَّيْخُ"]; // for Urdu too
const ENGLISH_WORDS = ["Handwriting", "quick,", "\"Jumps\"", "2026."];

const font = readData("letters").then((content) => new BaseLetters(content));
const storage = new Map(); // by the name of the database
const writers = new Map(); // promises, by handwriting; the one used last comes last
const previews = new Map(); // the same for handwritings that are not saved yet
let isPreparing = false;

answerCalls({
  // Get a handwriting ready. `files` are given for one that is not saved yet; it stays until it is forgotten.
  async open({ handwriting, database, files }) {
    if (files) previews.set(handwriting, makeWriter(files));
    await writerOf(handwriting, database);
  },

  async draw({ handwriting, database, word, seed }) {
    const writer = await writerOf(handwriting, database);
    const drawn = writer.draw(word, seed);
    if (!drawn) return null;
    const { ink, baseline, advance } = drawn;
    const picture = await toPng(ink, writer.hand.darkness);
    return {
      // The picture itself and not an address of it: so it never has to be given back, and works in every tab.
      src: new FileReaderSync().readAsDataURL(picture),
      width: ink.width, height: ink.height, baseline, advance, line_height: writer.hand.lineHeight,
    };
  },

  // Whether these files are a handwriting that can write. Resolves to its language, throws if not.
  async check({ profile, ink }) {
    const writer = await makeWriter({ profile, ink });
    for (const word of wordsFor(writer)) {
      const { baseline, advance } = writer.draw(word, 0);
      if (!Number.isFinite(baseline + advance)) throw new Error("words have no place on the line");
    }
    return writer.hand.language;
  },

  forget({ handwriting }) {
    writers.delete(handwriting);
    previews.delete(handwriting);
  },
});

async function writerOf(handwriting, database) {
  const found = previews.get(handwriting) ?? writers.get(handwriting) ?? readWriter(handwriting, database);
  if (!previews.has(handwriting)) {
    writers.delete(handwriting);
    writers.set(handwriting, found);
    if (writers.size > MOST_WRITERS) writers.delete(writers.keys().next().value);
  }
  try {
    return await found;
  } catch (error) {
    writers.delete(handwriting); // so that the next word tries again
    if (error instanceof Problem) throw error;
    console.error(error);
    throw new Problem("unreadable_handwriting", { cause: error });
  }
}

async function readWriter(handwriting, database) {
  if (!storage.has(database)) storage.set(database, await Saved.open(database));
  const writer = await makeWriter(await storage.get(database).files(handwriting));
  writer.draw(wordsFor(writer)[0], 0);
  if (!isPreparing) prepare(writer);
  return writer;
}

async function makeWriter({ profile, ink }) {
  const saved = await readProfile(profile, ink);
  return new (saved.language === "en" ? EnglishWriter : Writer)(saved, await font);
}

const wordsFor = ({ hand }) => (hand.language === "en" ? ENGLISH_WORDS : ARABIC_WORDS);

// Draw the letters of the base font one by one, whenever there is nothing else to do.
function prepare(writer) {
  isPreparing = writer.prepare();
  if (isPreparing) setTimeout(() => prepare(writer));
}
