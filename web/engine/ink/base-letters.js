// Letters that the writer's page did not have: a base font, drawn with the writer's pen width and letter size.
// A port of `redraw` in murmurink/handwriting/base_font.py. The centre lines come from data/letters.bin, which
// browser/build_page_data.py makes from the font.
import { round } from "../like-python.js";
import { Shape, disc, shrink, thickLine } from "./shapes.js";

const LARGER = 4; // drawn larger first, so that shrinking makes the edge as soft as scanned ink
const MISSING = [1, 1, 0, []]; // what the font gives for a character that it does not have
const LETTER = /\p{L}/u;

export class BaseLetters {
  constructor({ letters, leftToRight, xHeight }) {
    this.letters = letters;
    this.xHeight = xHeight; // rows of a small Latin x in the font
    this.ranges = leftToRight;
    this.runsLeftToRight = this.runsLeftToRight.bind(this);
  }

  // Width, height and baseline of a letter in the font.
  size(letter) {
    const [width, height, baseline] = this.find(letter);
    return { width, height, baseline };
  }

  has(letter) {
    return Object.hasOwn(this.letters, letter.key);
  }

  find(letter) {
    return this.has(letter) ? this.letters[letter.key] : MISSING;
  }

  // Whether a character that is not an Arabic letter runs from left to right, as digits do.
  runsLeftToRight(c) {
    if (LETTER.test(c)) return false; // foreign letters are never drawn
    const code = c.codePointAt(0);
    for (let i = 0; i < this.ranges.length && this.ranges[i] <= code; i += 2) if (code <= this.ranges[i + 1]) return true;
    return false;
  }

  // The letter in the size and with the pen of a writer: { ink, base }.
  draw(letter, [wide, tall], stroke) {
    const [, , baseline, bones] = this.find(letter);
    if (!bones.length) return { ink: new Shape(3, 3), base: 1 };
    const margin = stroke + 3;
    let [left, highest] = [Infinity, -Infinity];
    for (let i = 0; i < bones.length; i += 2) {
      highest = Math.max(highest, (baseline - bones[i]) * tall);
      left = Math.min(left, bones[i + 1]);
    }
    const points = new Map(); // by row and column of the centre line
    let [right, low] = [0, 0];
    for (let i = 0; i < bones.length; i += 2) {
      const x = (bones[i + 1] - left) * wide + margin;
      const y = highest - (baseline - bones[i]) * tall + margin;
      [right, low] = [Math.max(right, x), Math.max(low, y)];
      points.set(bones[i] * 1000 + bones[i + 1], [round(x * LARGER), round(y * LARGER)]);
    }
    const width = Math.trunc((right + margin) * LARGER) + 1;
    const height = Math.trunc((low + margin) * LARGER) + 1;
    const big = new Shape(width, height, new Uint8Array(width * height));
    drawBones(big, points, stroke);
    const ink = shrink(big, Math.floor(width / LARGER), Math.floor(height / LARGER));
    return { ink, base: highest + margin };
  }
}

const NEXT = [1, 1000, 1001, 999]; // the neighbours right, below, and below on both sides
const AROUND = [...NEXT, ...NEXT.map((step) => -step)];

function drawBones(big, points, stroke) {
  const pen = Math.max(1, round(stroke * LARGER));
  for (const [place, start] of points) {
    for (const step of NEXT) {
      const end = points.get(place + step);
      if (end) thickLine(big, start, end, pen);
    }
    // A dot of the font is only one lonely point, which no line reaches.
    if (!AROUND.some((step) => points.has(place + step))) disc(big, ...start, Math.max(1, Math.trunc(stroke * 2.4)));
  }
}
