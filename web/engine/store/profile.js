// Reads what a learned handwriting is saved as: profile.json and ink.npz, written by murmurink/handwriting/imitation.py and, for
// English, by murmurink/handwriting/english/profile.py.
//
// Such files may be damaged, or come from somebody else as a backup. So everything is checked here, before it is stored
// and again before anything is drawn. The limits are far above what a real handwriting has (five pages by ten writers:
// under 900 samples and 4 MB of ink), and low enough that no file can fill the memory or keep the browser busy.
import { length } from "../like-python.js";
import { readZip } from "./zip.js";

const VERSIONS = { ar: 2, ur: 2, en: 1 }; // of the saved form, by the languages that web/engine/ink/ can write
export const LARGEST_PROFILE = 8 * 1024 * 1024; // bytes of profile.json
export const LARGEST_INK = 40 * 1024 * 1024; // bytes of ink.npz
const LARGEST_UNPACKED = 80 * 1024 * 1024;
const MOST_SAMPLES = 10_000;
const LONGEST_SIDE = 2000; // pixels of one sample
const LONGEST_RUN = 60; // letters in one sample
const MOST_REPAIRS = 10_000;
const MOST_GAPS = 20_000;
const FAR = 10_000; // pixels

const decoder = new TextDecoder("utf-8", { fatal: true });

// The checked profile: { language, stroke, lineHeight, darkness, fontSize, gaps, sway, samples, repairs }; for English
// { slant, xHeight, joined } instead of fontSize, and letters that are plain characters. Each sample that is not from the base
// font has `pixels` (bytes), `width` and `height`. Throws an Error that says what is wrong.
export async function readProfile(profileBytes, inkBytes) {
  check(profileBytes.length <= LARGEST_PROFILE && inkBytes.length <= LARGEST_INK, "a file is too large");
  const saved = JSON.parse(decoder.decode(profileBytes));
  check(isObject(saved), "it is not a list of facts");
  const { language = "ar" } = saved; // files from before there were others do not name it
  check(Object.hasOwn(VERSIONS, language), "its language is unknown");
  check(saved.version === VERSIONS[language], `the form is not ${VERSIONS[language]}`);
  const isEnglish = language === "en";
  check(isObject(saved.gaps) && isObject(saved.repairs), "gaps or repairs are missing");
  check(isList(saved.samples, MOST_SAMPLES), "the samples are missing or too many");
  const inks = await readZip(inkBytes, { most: MOST_SAMPLES, largest: LARGEST_UNPACKED });
  const samples = saved.samples.map((sample, i) => readSample(sample, inks.get(`${i}.npy`), isEnglish));
  return {
    language,
    stroke: number(saved.stroke, 0.3, 100),
    lineHeight: number(saved.line_height, 5, 5000),
    darkness: number(saved.darkness, 0, 255),
    ...(isEnglish
      ? { slant: number(saved.slant, -2, 2), xHeight: number(saved.x_height, 1, 1000), joined: number(saved.joined, 0, 1) }
      : { fontSize: numbers(saved.font_size, 2, 0.01, 4, 2) }),
    gaps: { letter: numbers(saved.gaps.letter, MOST_GAPS, -FAR, FAR), word: numbers(saved.gaps.word, MOST_GAPS, -FAR, FAR) },
    sway: number(saved.sway, 0, 1000),
    samples,
    repairs: readRepairs(saved.repairs, samples, isEnglish),
  };
}

function readSample(sample, ink, isEnglish) {
  check(isObject(sample), "a sample is damaged");
  if (isEnglish) check(typeof sample.letters === "string", "a sample has no letters");
  const listed = isEnglish ? Array.from(sample.letters) : sample.letters;
  check(isList(listed, LONGEST_RUN) && listed.length, "a sample has no letters");
  const letters = isEnglish ? listed : listed.map(readLetter);
  const cost = number(sample.cost, -1000, 1000);
  if (!isEnglish && sample.from_font === true) {
    check(letters.length === 1, "a run of letters from the font");
    return { letters, cost, isFromFont: true };
  }
  check(ink, "a sample has no ink");
  const picture = readPicture(ink);
  const [rightPad, leftPad] = [sample.right_pad, sample.left_pad].map((pad) => number(pad, 0, picture.width - 1));
  check(Number.isInteger(rightPad) && Number.isInteger(leftPad) && rightPad + leftPad < picture.width, "a sample has no middle");
  return {
    letters, cost, isFromFont: false, ...picture, base: number(sample.base, -LONGEST_SIDE, 2 * LONGEST_SIDE),
    entry: readEdge(sample.entry, picture.height), exit: readEdge(sample.exit, picture.height), rightPad, leftPad,
  };
}

function readLetter(letter) {
  check(isList(letter, 3) && letter.length === 3, "a letter is damaged");
  const [text, joinedRight, joinedLeft] = letter;
  check(typeof text === "string" && [1, 2].includes(length(text)), "a letter is damaged");
  check(typeof joinedRight === "boolean" && typeof joinedLeft === "boolean", "a letter is damaged");
  return { text, joinedRight, joinedLeft };
}

// Top and bottom row of a joining stroke.
function readEdge(edge, height) {
  if (edge === null) return null;
  const [top, bottom] = numbers(edge, 2, 0, height, 2);
  check(top <= bottom, "a joint is upside down");
  return [top, bottom];
}

// An English repair is only the list of samples to avoid.
function readRepairs(repairs, samples, isEnglish) {
  const entries = Object.entries(repairs);
  check(entries.length <= MOST_REPAIRS, "too many repairs");
  return new Map(entries.map(([word, saved]) => {
    const repair = isEnglish ? { samples: saved, letters: [] } : saved;
    check(isObject(repair) && isList(repair.samples, MOST_SAMPLES) && isList(repair.letters, MOST_SAMPLES), "a repair is damaged");
    check(repair.samples.every((i) => Number.isInteger(i) && i >= 0 && i < samples.length), "a repair is damaged");
    return [word, { samples: repair.samples, letters: repair.letters.map(readLetter) }];
  }));
}

const NPY = "\x93NUMPY";
// The header that numpy writes for a picture of bytes.
const HEADER = /^\{'descr': '\|u1', 'fortran_order': (True|False), 'shape': \((\d{1,5}), (\d{1,5})\), \}\s*$/;

// A picture in the form of numpy.save.
function readPicture(bytes) {
  check(bytes.length > 10 && String.fromCharCode(...bytes.subarray(0, 6)) === NPY && bytes[6] === 1, "ink is damaged");
  const start = 10 + bytes[8] + 256 * bytes[9];
  const header = HEADER.exec(String.fromCharCode(...bytes.subarray(10, Math.min(start, 1000))));
  check(header, "ink is in an unknown form");
  const [height, width] = [Number(header[2]), Number(header[3])];
  check(width > 0 && height > 0 && Math.max(width, height) <= LONGEST_SIDE, "a sample has an impossible size");
  check(bytes.length === start + width * height, "ink is cut off");
  const pixels = bytes.subarray(start);
  if (header[1] === "False" || width === 1 || height === 1) return { width, height, pixels };
  // Column by column, as numpy keeps a turned picture.
  return { width, height, pixels: pixels.map((_, i) => pixels[Math.floor(i / width) + (i % width) * height]) };
}

const isObject = (value) => typeof value === "object" && value !== null && !Array.isArray(value);
const isList = (value, most) => Array.isArray(value) && value.length <= most;

function number(value, low, high) {
  check(typeof value === "number" && value >= low && value <= high, "a number is missing or impossible");
  return value;
}

function numbers(values, most, low, high, least = 0) {
  check(isList(values, most) && values.length >= least, "a list of numbers is damaged");
  values.forEach((value) => number(value, low, high));
  return values;
}

function check(isRight, reason) {
  if (!isRight) throw new Error(`This is not a handwriting of Murmurink: ${reason}`);
}
