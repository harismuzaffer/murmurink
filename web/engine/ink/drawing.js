// Writes words with a hand's samples: a port of murmurink/handwriting/drawing.py, where the reasons for the numbers are.
// The same word and seed give the same ink on both sides; tests/engine/test_ink.py compares them: change both together.
//
// A drawing is { ink, base, samples, moves }: the ink, the row of its writing line, the samples in drawing order, and
// for each where a point of its ink went, as [a, b, c, d, e, f] for x' = a x + b y + c and y' = d x + e y + f.
import { PythonRandom, clip, crc32, percentile, round } from "../like-python.js";
import { asDrawn, clean, isAlnum, splitGroups } from "./letters.js";
import { FAINT, INK, Shape, lean, moveRows } from "./shapes.js";

const SIZE_CHANGE = 0.03; // share of the size
const SLANT_CHANGE = 0.035; // sideways shift per pixel of height, about 2 degrees
const NARROW = 8; // letters up to this many pen widths, such as an alef with its foot
export const KEPT_PATHS = 6; // cheapest beginnings that are followed while choosing samples
const LARGEST = 16_000_000; // pixels. Only a damaged handwriting comes near, and it must not fill the memory.
const NO_REPAIR = { samples: new Set(), letters: new Set() };

// A word that no handwriting can draw, for example an emoji that the base font lacks: a ValueError in Python.
export class CannotDraw extends Error {}

export function drawWord(hand, word, seed) {
  const text = clean(word, hand.language);
  const chance = new PythonRandom(crc32(`${text}|${seed}`));
  const repair = hand.repairs.get(text) ?? NO_REPAIR;
  const [placed, used, moves] = [[], [], []];
  for (const letters of splitGroups(asDrawn(Array.from(text), hand.font.runsLeftToRight), hand.language)) {
    const samples = chooseSamples(hand, letters, chance, repair);
    used.push(...samples);
    const group = join(samples, hand.stroke);
    const { ink, base, change } = vary(group.ink, group.base, chance);
    moves.push(group.moves.map((move) => after(change, move)));
    let x = 0;
    if (placed.length) {
      const before = placed.at(-1);
      x = leftOf(before, ink, base, gap(hand, chance), hand.stroke);
      // Punctuation must not slide under the tail of the letter before it.
      if (!isAlnum(letters[0].text) && letters[0].text !== "ء") x = Math.min(x, before.x - ink.width);
    }
    placed.push({ ink, x, base });
  }
  if (!placed.length) throw new CannotDraw();
  corners(placed).forEach(([left, top], i) => {
    for (const move of moves[i]) {
      move[2] += left;
      move[5] += top;
    }
  });
  return { ...paste(placed), samples: used, moves: moves.flat() };
}

// First `move`, then `change`.
function after([a, b, c, d, e, f], [p, q, r, s, t, u]) {
  return [a * p + b * s, a * q + b * t, a * r + b * u + c, d * p + e * s, d * q + e * t, d * r + e * u + f];
}

// Room between two groups of letters, as this writer leaves it.
export function gap(hand, chance) {
  const values = hand.gaps.letter;
  if (values.length < 4) return hand.stroke;
  return chance.uniform(percentile(values, 35), percentile(values, 65));
}

// Cheapest way to cover the group: few joints, clean samples, joints that fit (dynamic programming).
function chooseSamples(hand, letters, chance, repair) {
  const paths = Array.from({ length: letters.length + 1 }, () => []); // per position: { cost, sample, before }
  paths[0] = [{ cost: 0, sample: null, before: null }];
  const cheapestFirst = (a, b) => a.cost - b.cost;
  for (let start = 0; start < letters.length; start++) {
    for (let end = start + 1; end <= letters.length; end++) {
      for (const sample of hand.options(letters.slice(start, end))) {
        let own = 1 + sample.cost + chance.uniform(0, 0.5);
        if (repair.samples.has(sample)) own += 5;
        if (!sample.isFromFont && sample.letters.some(({ key }) => repair.letters.has(key))) own += 9;
        let best = null;
        for (const before of paths[start]) {
          const cost = before.cost + own + jointCost(before.sample, sample, hand.stroke);
          if (!best || cost < best.cost) best = { cost, sample, before };
        }
        paths[end].push(best);
      }
    }
    paths[start + 1] = paths[start + 1].sort(cheapestFirst).slice(0, KEPT_PATHS);
  }
  const chosen = [];
  for (let path = paths.at(-1)[0]; path.sample; path = path.before) chosen.unshift(path.sample);
  return chosen;
}

// How badly two joining strokes fit: difference in height and in thickness.
export function jointCost(right, left, stroke) {
  if (!right?.exit || !left.entry) return 0;
  const rise = middle(right.exit) - right.base - (middle(left.entry) - left.base);
  const thickness = right.exit[1] - right.exit[0] - (left.entry[1] - left.entry[0]);
  return (0.25 * Math.abs(rise)) / stroke + (0.3 * Math.abs(thickness)) / stroke;
}

const middle = ([top, bottom]) => (top + bottom) / 2;

// Change size and slant a little, so that the same letters do not look like copies.
export function vary(ink, base, chance) {
  const exactWide = 1 + chance.uniform(-SIZE_CHANGE, SIZE_CHANGE);
  const exactTall = 1 + chance.uniform(-SIZE_CHANGE, SIZE_CHANGE);
  const exactSlant = chance.uniform(-SLANT_CHANGE, SLANT_CHANGE);
  // Leaning moves the top one way and the bottom the other, so both sides need room.
  const side = Math.ceil(Math.abs(exactSlant) * ink.height) + 1;
  const [wide, tall, slant, shift] = [exactWide, exactTall, exactSlant, side - exactSlant * base].map(Math.fround);
  const [width, height] = [Math.ceil(ink.width * exactWide) + 2 * side, Math.ceil(ink.height * exactTall) + 1];
  const varied = lean(ink, wide, slant, shift, tall, width, height);
  const columns = varied.columns(FAINT);
  if (!columns) return { ink, base, change: [1, 0, 0, 0, 1, 0] };
  // The empty sides would count as room between letters.
  const [first, last] = columns;
  return { ink: varied.cut(first, 0, last + 1, height), base: base * exactTall, change: [wide, slant, shift - first, 0, tall, 0] };
}

// Draw samples as one connected group, from right to left.
export function join(samples, stroke) {
  const placed = [];
  let [x, before] = [0, null];
  for (const sample of samples) {
    const { ink, base } = bendTo(before, sample, stroke);
    x -= ink.width - sample.rightPad;
    placed.push({ ink, x, base });
    x += sample.leftPad;
    before = sample;
  }
  const moves = corners(placed).map(([left, top], i) => [1, 0, left, 0, 1, top + placed[i].base - samples[i].base]);
  return { ...paste(placed), moves };
}

// Slide and taper the start of a sample so that its joining stroke continues the one before.
function bendTo(before, sample, stroke) {
  if (!before?.exit || !sample.entry) return sample;
  const [top, bottom] = before.exit.map((row) => row - before.base + sample.base);
  const shift = middle([top, bottom]) - middle(sample.entry);
  const ratio = clip((bottom - top) / Math.max(1, sample.entry[1] - sample.entry[0]), 0.6, 1.6);
  // Extra rows, or tails that move would be cut off flat.
  const pad = Math.trunc(Math.abs(shift) + stroke) + 2;
  const ink = sample.ink.padded(pad, 0);
  const { width, height } = ink;
  const edge = width - sample.rightPad;
  // Bending would tear a hamza above an alef, so a narrow letter moves as a whole. Not with a joint on its left, which
  // must stay where the next letter expects it.
  const movesWhole = edge < NARROW * stroke && !sample.exit;
  const center = middle(sample.entry) + pad;
  const rows = new Float32Array(width * height);
  for (let x = 0; x < width; x++) {
    const distance = Math.max(0, edge - 1 - x);
    const near = clip(1 - distance / Math.max(2 * stroke, 0.5 * edge), 0, 1);
    const blend = movesWhole ? 1 : near * near * (3 - 2 * near);
    const taper = movesWhole ? 1 : clip(1 - distance / (2.5 * stroke), 0, 1);
    const scale = 1 + (ratio - 1) * taper;
    // Only the joint gets thicker or thinner; what is above and below it keeps its shape.
    for (let y = 0; y < height; y++) {
      const fromMiddle = y - center - shift * blend;
      const atJoint = clip(fromMiddle, -1.5 * stroke, 1.5 * stroke);
      rows[y * width + x] = center + fromMiddle + atJoint * (1 / scale - 1);
    }
  }
  return { ink: moveRows(ink, rows), base: sample.base + pad };
}

// Column for `ink` so that it sits `room` pixels to the left of the shape before it.
export function leftOf(before, ink, base, room, stroke) {
  const top = Math.trunc(Math.max(before.base, base)) + 1;
  const height = top + Math.trunc(Math.max(before.ink.height - before.base, ink.height - base)) + 2;
  const distance = sideGap(before.ink, Math.trunc(top - before.base), ink, Math.trunc(top - base), height, stroke);
  if (distance === null) return round(before.x - room - ink.width);
  // Letters may tuck under each other, but by no more than half of the smaller one.
  const limit = before.x - ink.width + 0.5 * Math.min(ink.width, before.ink.width);
  return round(Math.min(before.x + distance - room, limit));
}

// Smallest sideways distance between two shapes, looking a little up and down.
function sideGap(right, rightTop, left, leftTop, height, stroke) {
  const reach = (Math.trunc(3 * stroke) | 1) >> 1;
  const edges = new Float64Array(height).fill(Infinity); // the left edge of the right shape
  for (let y = 0; y < right.height; y++) {
    const start = y * right.width;
    let x = 0;
    while (x < right.width && !(right.data[start + x] > INK)) x++;
    if (x < right.width) edges[y + rightTop] = x;
  }
  let nearest = Infinity;
  for (let y = 0; y < left.height; y++) {
    const start = y * left.width;
    let x = left.width - 1;
    while (x >= 0 && !(left.data[start + x] > INK)) x--;
    if (x < 0) continue;
    const row = y + leftTop;
    for (let near = Math.max(0, row - reach); near <= Math.min(height - 1, row + reach); near++) {
      nearest = Math.min(nearest, edges[near] - x);
    }
  }
  return Number.isFinite(nearest) ? nearest : null;
}

// Column and row where paste() puts the top left corner of each shape.
function corners(placed) {
  const left = Math.min(...placed.map(({ x }) => x));
  const base = Math.max(...placed.map((one) => round(one.base)));
  return placed.map((one) => [one.x - left, base - round(one.base)]);
}

// Merge shapes on one writing line into one picture.
export function paste(placed) {
  const left = Math.min(...placed.map(({ x }) => x));
  const right = Math.max(...placed.map(({ x, ink }) => x + ink.width));
  const base = Math.max(...placed.map((one) => round(one.base)));
  const below = Math.max(...placed.map((one) => one.ink.height - round(one.base)));
  const [width, height] = [right - left, base + Math.max(1, below)];
  if (!(width * height <= LARGEST)) throw new Error(`a drawing of ${width} x ${height} pixels is too large`);
  const canvas = new Shape(width, height);
  corners(placed).forEach(([x, top], i) => canvas.merge(placed[i].ink, x, top));
  return { ink: canvas, base };
}

// Cut away the empty edges. Returns the ink and its writing line, which may lie outside it.
export function trim({ ink, base }) {
  const rows = ink.rows(FAINT);
  if (!rows) throw new CannotDraw();
  const [left, right] = ink.columns(FAINT);
  return { ink: ink.cut(left, rows[0], right + 1, rows[1] + 1), base: base - rows[0] };
}
