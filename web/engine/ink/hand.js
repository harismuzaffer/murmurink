// Everything needed to write like one person: a port of murmurink/handwriting/samples.py, without what only learning needs.
//
// A sample is ink that stands for one or more letters: { letters, ink, base, entry, exit, rightPad, leftPad, cost,
// isFromFont }. Rows count from the top of `ink`; `base` is the row of the writing line; `entry` and `exit` are the
// top and bottom row of the joining stroke at the right and at the left edge, or null; the pads are columns that hang past
// the joint, such as dots.
import { letter } from "./letters.js";
import { Shape } from "./shapes.js";

// How much readability the writer's own ink may lose before the base font steps in. Urdu letters are harder to cut out of a
// page, and a tidy letter of the font is better than a wrong one.
const FONT_COST = { ar: 3, ur: 2 };
const LEVELS = Float32Array.from({ length: 256 }, (_, byte) => byte / 255);

export class Hand {
  // `profile` comes from readProfile(), `font` is a BaseLetters.
  constructor(profile, font) {
    const { language, stroke, lineHeight, darkness, fontSize, gaps, sway } = profile;
    Object.assign(this, { language, stroke, lineHeight, darkness, fontSize, gaps, sway, font });
    const samples = profile.samples.map((sample) => this.readSample(sample));
    this.samples = grouped(samples);
    this.repairs = new Map();
    for (const [word, repair] of profile.repairs) {
      this.repairs.set(word, {
        samples: new Set(repair.samples.map((i) => samples[i])),
        letters: new Set(repair.letters.map((one) => intern(one).key)),
      });
    }
  }

  readSample(saved) {
    const letters = saved.letters.map(intern);
    if (saved.isFromFont) return { letters, cost: saved.cost, isFromFont: true, isDrawn: false };
    // Not a copy with "...", which would unpack the ink of every sample.
    return Object.assign(withInk(saved), { letters, isFromFont: false });
  }

  // Samples for exactly these letters. A single letter always has at least the base font's.
  options(letters) {
    const name = nameOf(letters);
    let found = this.samples.get(name);
    if (!found && letters.length > 1) return [];
    if (!found) {
      found = [{ letters, cost: FONT_COST[this.language], isFromFont: true, isDrawn: false }];
      this.samples.set(name, found);
    }
    for (const sample of found) if (sample.isDrawn === false) this.drawFromFont(sample);
    return found;
  }

  // Letters of the font are drawn when they are first needed: all of them together take over half a second.
  drawFromFont(sample) {
    Object.assign(sample, this.fontSample(sample.letters[0]), { isDrawn: true });
  }

  // The base font's letter in the writer's size and pen width: all of a sample but its cost.
  fontSample(one) {
    const { ink, base } = this.font.draw(one, this.fontSize, this.stroke);
    const sample = { ink, base, entry: null, exit: null, rightPad: 0, leftPad: 0 };
    // Joints sit on the writing line; higher parts, such as the arm of a kaf, may reach further out.
    const columns = columnsBetween(ink, base - 2.5 * this.stroke, base + 1.5 * this.stroke);
    const [top, bottom] = rowsBetween(ink, base - 3 * this.stroke, base + 2 * this.stroke);
    const half = Math.trunc(this.stroke / 2);
    if (one.joinedRight && columns) {
      const cut = Math.max(2, columns[1] - half);
      sample.entry = jointAt(ink, cut - 2, base);
      clear(ink, top, bottom, cut, ink.width); // opens the round end of the pen stroke
      sample.rightPad = ink.width - cut;
    }
    if (one.joinedLeft && columns) {
      const cut = columns[0] + half;
      sample.exit = jointAt(ink, cut, base);
      clear(ink, top, bottom, 0, cut);
      sample.leftPad = cut;
    }
    return sample;
  }
}

// A saved sample with its ink. Kept as bytes, a quarter of the size; a word needs only a few of them.
export function withInk({ pixels, width, height, base, entry, exit, rightPad, leftPad, cost }) {
  return {
    base, entry, exit, rightPad, leftPad, cost,
    get ink() {
      const ink = new Shape(width, height);
      for (let place = 0; place < pixels.length; place++) ink.data[place] = LEVELS[pixels[place]];
      return ink;
    },
  };
}

const intern = ({ text, joinedRight, joinedLeft }) => letter(text, joinedRight, joinedLeft);
const nameOf = (letters) => letters.map(({ key }) => key).join(" ");

function grouped(samples) {
  const groups = new Map();
  for (const sample of samples) {
    const name = nameOf(sample.letters);
    if (groups.has(name)) groups.get(name).push(sample);
    else groups.set(name, [sample]);
  }
  return groups;
}

const rowsBetween = (ink, top, bottom) => [Math.max(0, Math.trunc(top)), Math.min(ink.height, Math.trunc(bottom))];

function columnsBetween(ink, from, to) {
  const [top, bottom] = rowsBetween(ink, from, to);
  return bottom > top ? ink.cut(0, top, ink.width, bottom).columns(0.5) : null;
}

function clear(ink, top, bottom, left, right) {
  for (let y = top; y < bottom; y++) ink.data.fill(0, y * ink.width + left, y * ink.width + right);
}

// Top and bottom of the joining stroke in two columns: the run of ink nearest to the writing line.
function jointAt(ink, left, base) {
  let [best, run] = [null, null];
  const distance = ([top, bottom]) => Math.abs((top + bottom - 1) / 2 - base);
  for (let y = 0; y <= ink.height; y++) {
    const start = y * ink.width + left;
    const isInk = y < ink.height && (ink.data[start] > 0.5 || (left + 1 < ink.width && ink.data[start + 1] > 0.5));
    if (isInk) {
      run ??= [y, y];
      run[1] = y + 1;
    } else if (run) {
      if (!best || distance(run) < distance(best)) best = run;
      run = null;
    }
  }
  return best;
}
