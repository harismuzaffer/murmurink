// One person's English handwriting, ready to write any word: a port of murmurink/handwriting/english/{samples,drawing,profile}.py,
// where the reasons for the numbers are. tests/engine/test_ink.py compares them: change both together.
//
// A Latin word seen in a mirror runs from right to left, like an Arabic one. So samples are kept mirrored, and the code that
// joins, spaces and varies Arabic letters is used for them as it is. A finished word is mirrored back and leaned.
import { PythonRandom, clip, crc32, hasSpace, length } from "../like-python.js";
import { CannotDraw, KEPT_PATHS, gap, join, jointCost, leftOf, paste, trim, vary } from "./drawing.js";
import { withInk } from "./hand.js";
import { LONGEST_WORD, cleanEnglish, isWritable, letter } from "./letters.js";
import { Shape, lean } from "./shapes.js";

const FONT_COST = 3; // how much readability the writer's own ink may lose before the base font steps in
const LONGEST_RUN = 12; // letters of one sample
const STUB = 0.7; // cost of a connecting stroke that meets no other
const STUB_ROOM = 0.6;
const LEAST_ROOM = 0.7; // between letters that are not joined, in pen widths
const LARGEST_CHANGE = 2; // of a word's height on the line, in standard deviations
const VISIBLE = Math.fround(0.1);
const PREPARED = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789.,;:!?'\"-()&";

class EnglishHand {
  constructor(profile, font) {
    const { language, stroke, lineHeight, darkness, slant, xHeight, joined, gaps, sway } = profile;
    Object.assign(this, { language, stroke, lineHeight, darkness, slant, xHeight, joined, gaps, sway, font });
    const samples = profile.samples.map((saved) => Object.assign(withInk(saved), { text: saved.letters.join("") }));
    this.samples = new Map();
    for (const sample of samples) this.samples.set(sample.text, [...(this.samples.get(sample.text) ?? []), sample]);
    this.avoided = new Map(); // by word: the samples that made it unreadable
    for (const [word, repair] of profile.repairs) this.avoided.set(word, new Set(repair.samples.map((i) => samples[i])));
    this.fromFont = new Map();
  }

  // Samples of exactly these letters. A single letter always has the base font's as well, which costs much.
  options(letters) {
    const own = this.samples.get(letters.join("")) ?? [];
    return letters.length > 1 ? own : [...own, this.fontSample(letters[0])];
  }

  // The base font's letter in the writer's size and pen width.
  fontSample(text) {
    if (!this.fromFont.has(text)) {
      const scale = this.xHeight / this.font.xHeight;
      const { ink, base } = this.font.draw(letter(text, false, false), [scale, scale], this.stroke);
      this.fromFont.set(text, { ink: mirrored(ink), base, entry: null, exit: null, rightPad: 0, leftPad: 0, cost: FONT_COST });
    }
    return this.fromFont.get(text);
  }
}

// The same as Writer for the languages of the Arabic script.
export class EnglishWriter {
  constructor(profile, font) {
    this.hand = new EnglishHand(profile, font);
    this.unprepared = Array.from(PREPARED);
  }

  // Draws one more letter of the base font ahead of time. Returns whether there are more.
  prepare() {
    const next = this.unprepared.pop();
    if (next) this.hand.fontSample(next);
    return this.unprepared.length > 0;
  }

  draw(word, seed) {
    if (!word || length(word) > LONGEST_WORD || hasSpace(word) || !isWritable(word, "en")) return null;
    try {
      return this.write(word, seed);
    } catch (error) {
      if (error instanceof CannotDraw) return null;
      throw error;
    }
  }

  write(word, seed) {
    const drawing = drawWord(this.hand, word, seed);
    const { ink, base } = trim({ ink: leaned(mirrored(drawing.ink), this.hand.slant), base: drawing.base });
    const chance = new PythonRandom(crc32(`${word}|${seed}|stray`));
    const lift = clip(chance.gauss(0, 1), -LARGEST_CHANGE, LARGEST_CHANGE) * this.hand.sway;
    return { ink, baseline: base + lift, advance: ink.width - this.overhang(ink, base) };
  }

  // Columns by which the top of a leaning last letter reaches over the space after the word. The next word leans the same
  // way, so there is room for it.
  overhang(ink, base) {
    const { slant, xHeight } = this.hand;
    const top = Math.max(0, Math.trunc(base - xHeight));
    const bottom = Math.min(ink.height, Math.max(top + 1, Math.trunc(base) + 1));
    if (slant <= 0 || top >= bottom) return 0;
    const columns = ink.cut(0, top, ink.width, bottom).columns(VISIBLE);
    return columns ? Math.min(ink.width - 1 - columns[1], slant * top) : 0;
  }
}

// Draws a word, mirrored and without its slant.
function drawWord(hand, word, seed) {
  const text = cleanEnglish(word);
  if (!text) throw new CannotDraw();
  const chance = new PythonRandom(crc32(`${text}|${seed}`));
  const samples = chooseSamples(hand, Array.from(text), chance, hand.avoided.get(text) ?? new Set());
  const groups = [[samples[0]]];
  for (const [i, sample] of samples.slice(1).entries()) {
    if (samples[i].exit && sample.entry) groups.at(-1).push(sample);
    else groups.push([sample]);
  }
  const placed = [];
  for (const [number, group] of groups.entries()) {
    const joined = join(group, hand.stroke);
    const { ink, base } = vary(joined.ink, joined.base, chance);
    let x = 0;
    if (placed.length) {
      // A connecting stroke that meets no other fills a part of the room.
      const hasStub = groups[number - 1].at(-1).exit || group[0].entry;
      const room = Math.max(gap(hand, chance), LEAST_ROOM * hand.stroke) * (hasStub ? STUB_ROOM : 1);
      x = leftOf(placed.at(-1), ink, base, room, hand.stroke);
    }
    placed.push({ ink, x, base });
  }
  return paste(placed);
}

// Cheapest way to cover the word: few pieces, usual samples, connecting strokes that fit (dynamic programming).
function chooseSamples(hand, letters, chance, avoided) {
  const paths = Array.from({ length: letters.length + 1 }, () => []); // per position: { cost, sample, before }
  paths[0] = [{ cost: 0, sample: null, before: null }];
  for (let start = 0; start < letters.length; start++) {
    for (let end = start + 1; end <= Math.min(letters.length, start + LONGEST_RUN); end++) {
      for (const sample of hand.options(letters.slice(start, end))) {
        let own = 1 + sample.cost + chance.uniform(0, 0.7);
        if (avoided.has(sample)) own += 5;
        own += STUB * (Number(start === 0 && !!sample.entry) + Number(end === letters.length && !!sample.exit));
        let best = null;
        for (const before of paths[start]) {
          const cost = before.cost + own + meeting(before.sample, sample, hand);
          if (!best || cost < best.cost) best = { cost, sample, before };
        }
        paths[end].push(best);
      }
    }
    paths[start + 1] = paths[start + 1].sort((a, b) => a.cost - b.cost).slice(0, KEPT_PATHS);
  }
  const chosen = [];
  for (let path = paths.at(-1)[0]; path.sample; path = path.before) chosen.unshift(path.sample);
  return chosen;
}

// How badly two neighbours fit.
function meeting(before, after, hand) {
  if (!before) return 0;
  if (!before.exit !== !after.entry) return STUB;
  if (!before.exit) return 0.8 * hand.joined; // lifting the pen is unusual for somebody who joins letters
  return jointCost(before, after, hand.stroke);
}

function mirrored({ width, height, data }) {
  const result = new Shape(width, height);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) result.data[y * width + x] = data[(y + 1) * width - 1 - x];
  }
  return result;
}

// Shears a picture to the right, or with a negative slant to the left. Rows stay where they are.
function leaned(ink, slant) {
  const room = Math.ceil(Math.abs(slant) * ink.height) + 1;
  const start = slant > 0 ? slant * ink.height : 0;
  return lean(ink, 1, Math.fround(-slant), Math.fround(start), 1, ink.width + room, ink.height);
}
