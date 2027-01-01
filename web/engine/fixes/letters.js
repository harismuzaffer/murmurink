// How words are compared: the part of murmurink/fixes/phrases.py about letters and sounds. tests/engine/test_corrections.py
// compares the two: change both together.
import { split } from "../like-python.js";

export const WORD = "\\p{L}\\p{N}_"; // what Python calls \w
const MARKS = new RegExp(`[^${WORD}]|_`, "gu"); // also ', which is dropped as well
const VOWEL_SIGNS = /[\u0610-\u061a\u064b-\u065f\u0670\u0640]/g; // Arabic; also the lengthening stroke

// The text as it is compared: lower case, without spaces, marks and Arabic vowel signs.
export const letters = (text) => text.toLowerCase().replace(VOWEL_SIGNS, "").replace(MARKS, "");

// The letters of each word, with spaces between the words.
export const simple = (text) => split(text).map(letters).filter(Boolean).join(" ");

// Spelling to sound, in this order. Capitals are single sounds: S = sh, C = ch, J = j, T = th.
const SOUNDS = [
  ["tch", "C"], ["dge", "J"], ["sch", "S"], ["sh", "S"], ["ch", "C"], ["th", "T"], ["dh", "d"], ["ph", "f"],
  ["kh", "k"], ["gh", "g"], ["wh", "w"], ["ck", "k"], ["dj", "J"], ["zh", "J"], ["j", "J"], ["q", "k"], ["x", "ks"],
  ["ce", "si"], ["ci", "si"], ["cy", "si"], ["c", "k"],
];
const SCRIPT = { // Arabic and Urdu letters
  "ا": "a", "أ": "a", "إ": "i", "آ": "a", "ٱ": "a", "ى": "a", "ة": "a", "ء": "", "ؤ": "u", "ئ": "i", "ع": "a",
  "و": "w", "ي": "y", "ی": "y", "ے": "i", "ب": "b", "پ": "p", "ت": "t", "ط": "t", "ٹ": "t", "ث": "T", "ج": "J",
  "چ": "C", "ح": "h", "ه": "h", "ہ": "h", "ھ": "h", "ۃ": "a", "خ": "k", "د": "d", "ض": "d", "ڈ": "d", "ذ": "z",
  "ز": "z", "ظ": "z", "ژ": "J", "ر": "r", "ڑ": "r", "س": "s", "ص": "s", "ش": "S", "غ": "g", "ق": "k", "ك": "k",
  "ک": "k", "گ": "g", "ڤ": "v", "ف": "f", "ل": "l", "م": "m", "ن": "n", "ں": "n",
};
const SILENT_END = /(?<=[a-z]{2})(ah|er)$/; // "Mashaller" for "Mashallah"
const ALL_SOUNDS = "abdfghiklmnprstuvwyzSCJT";
const NOT_A_SOUND = new RegExp(`[^${ALL_SOUNDS}]`, "gu");
const REPEATED = /([aiu])[aiu]+|(.)\2+/g;
export const VOWELS = "aiu";
export const STRONG = "bdfgklmnprstvzSCJT"; // hard to miss: h, w and y come and go

// Keeps the last answers of a slow function of one text: the same words are asked about again and again.
export function remember(work, most = 20_000) {
  const known = new Map();
  return (text) => {
    if (!known.has(text)) {
      if (known.size >= most) known.clear();
      known.set(text, work(text));
    }
    return known.get(text);
  };
}

// Roughly how some letters sound. Vowels are only a (a), i (e, i) or u (o, u): accents differ most in them.
const sounds = remember((written) => {
  let text = Array.from(written, (c) => SCRIPT[c] ?? c).join("").replace(SILENT_END, "a");
  for (const [spelling, sound] of SOUNDS) text = text.replaceAll(spelling, sound);
  return squeeze(text.replace(/[ey]/g, "i").replaceAll("o", "u").replace(NOT_A_SOUND, ""));
});

// How several words sound together.
export const soundOf = remember((words) => squeeze(split(words).map(sounds).join("")));

// A run of vowels is one sound, and so is a doubled consonant.
const squeeze = (sound) => sound.replace(REPEATED, "$1$2");

// What it costs to take one sound for another; anything else costs UNLIKE.
const NEAR = `
  sz .4  sS .4  sT .4  zT .4  zJ .5  zd .6  CJ .4  CS .4  SJ .5  Ct .6  dt .4  dT .4  tT .4  dJ .6
  kg .4  kh .6  gh .6  bp .3  fv .3  bv .4  pf .5  bf .6  vw .3  fw .5  mn .5  lr .6
  ai .3  au .2  iu .3  iy .1  uw .1
`;
const EASILY_LOST = { a: 0.25, i: 0.25, u: 0.25, h: 0.35, w: 0.4, y: 0.4, r: 0.5 };
export const UNLIKE = 1.2;
export const CHEAPEST_CHANGE = 0.3; // of the strong consonants in the lists above
export const CHEAPEST_DROP = 0.5;
const COUNT = ALL_SOUNDS.length;
const NUMBER = Object.fromEntries(Array.from(ALL_SOUNDS, (sound, i) => [sound, i]));
const DROP = Float64Array.from(ALL_SOUNDS, (sound) => EASILY_LOST[sound] ?? 1);
const CHANGE = new Float64Array(COUNT * COUNT).fill(UNLIKE);
for (let i = 0; i < COUNT; i++) CHANGE[i * COUNT + i] = 0;
for (const [, one, other, cost] of NEAR.matchAll(/(\w)(\w) (\.\d)/g)) {
  CHANGE[NUMBER[one] * COUNT + NUMBER[other]] = CHANGE[NUMBER[other] * COUNT + NUMBER[one]] = Number(cost);
}

export const changeCost = (one, other) => CHANGE[NUMBER[one] * COUNT + NUMBER[other]];

const count = (sound, isCounted) => Array.from(sound).filter(isCounted).length;
// How many sounds carry the word.
export const consonants = (sound) => count(sound, (c) => !VOWELS.includes(c));
// How many consonants are hard to miss.
export const strength = (sound) => count(sound, (c) => STRONG.includes(c));
export const lastStrong = (sound) => Array.from(sound).findLast((c) => STRONG.includes(c));

// How different two sounds are: the cheapest changes from one to the other (edit distance).
// Stops early when it is certain to be more than `enough`; the result is then some larger number.
export function distance(one, other, enough = 99) {
  const columns = Array.from(other, (sound) => NUMBER[sound]);
  const row = new Float64Array(columns.length + 1);
  columns.forEach((sound, i) => (row[i + 1] = row[i] + DROP[sound]));
  for (const mine of one) {
    const change = NUMBER[mine] * COUNT;
    const drop = DROP[NUMBER[mine]];
    let diagonal = row[0];
    let left = diagonal + drop;
    row[0] = left;
    let least = left;
    for (let i = 0; i < columns.length; i++) {
      const up = row[i + 1];
      left = Math.min(left + DROP[columns[i]], up + drop, diagonal + CHANGE[change + columns[i]]);
      row[i + 1] = left;
      if (left < least) least = left;
      diagonal = up;
    }
    if (least > enough) return enough + 1;
  }
  return row[columns.length];
}
