// Harakat over and under a drawn word, as strokes of the writer's pen: a port of murmurink/handwriting/harakat.py, where the
// reasons for the rules are. tests/engine/test_ink.py compares the two: change both together.
//
// The letters come first and are never touched: a word looks the same with and without harakat.
import { PythonRandom, crc32, percentile, round } from "../like-python.js";
import { CannotDraw } from "./drawing.js";
import { clean, letter, orderOnPaper } from "./letters.js";
import { FAINT, INK, Shape, pieces, shrink, solidOf, thickPath, widened } from "./shapes.js";

const [FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN] = "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652";
const HARAKAT = new Set([FATHATAN, DAMMATAN, KASRATAN, FATHA, DAMMA, KASRA, SHADDA, SUKUN]);
const BELOW = [KASRA, KASRATAN];
const ALEF = "ا";
const STEMS = "اأآٱل"; // letters whose mark belongs at the tip of the stem

// Centre lines, drawn from right to left as by hand. 1 is the length of a fatha; y points down.
const LINE = [[0.48, -0.24], [0.1, -0.07], [-0.48, 0.24]];
const WAW = [[0.08, 0.02], [-0.1, -0.16], [0.02, -0.42], [0.28, -0.4], [0.38, -0.16], [0.2, 0.16], [-0.42, 0.44]];
const moved = (line, x, y) => line.map((point) => [point[0] + x, point[1] + y]);
const TWO_LINES = [moved(LINE, 0, -0.2), moved(LINE, 0, 0.2)];
const STROKES = {
  [FATHA]: [LINE],
  [KASRA]: [LINE],
  [FATHATAN]: TWO_LINES,
  [KASRATAN]: TWO_LINES,
  [DAMMA]: [WAW],
  [DAMMATAN]: [moved(WAW, 0.32, 0), moved(WAW, -0.34, 0)],
  [SUKUN]: [[[0.02, -0.25], [-0.2, -0.15], [-0.22, 0.1], [0, 0.24], [0.22, 0.1], [0.2, -0.14], [0, -0.25]]],
  [SHADDA]: [[[0.5, -0.24], [0.42, 0.12], [0.22, 0.16], [0.05, -0.16], [-0.02, 0.14], [-0.22, 0.24], [-0.42, 0.12], [-0.5, -0.24]]],
};
const CURVES = Object.fromEntries(Object.entries(STROKES).map(([mark, lines]) => [mark, lines.map(smooth)]));
const SIZE = 0.36; // length of a fatha as a share of the height of an alef
const PEN = 0.85; // small marks are written with less pressure
const THICKEST = 0.09; // of the height of an alef: with more, the loop of a damma closes
// Room between two written lines, shared out so that the marks of one line never reach those of the line above.
const ROOM_ABOVE = 0.66;
const ROOM_BELOW = 0.33;
const LARGER = 4; // drawn larger first, so that shrinking makes the edge as soft as scanned ink

export const hasHarakat = (word) => [...word].some((c) => HARAKAT.has(c));
export const withoutHarakat = (word) => [...word].filter((c) => !HARAKAT.has(c)).join("");

// Adds harakat in the size and pen width of one hand.
export class HarakatPen {
  constructor(hand) {
    this.hand = hand;
    this.alef = hand.font.size(letter(ALEF, false, false)).height * hand.fontSize[1];
    this.unit = SIZE * this.alef;
    this.width = Math.max(1.5, Math.min(PEN * hand.stroke, THICKEST * this.alef));
    this.places = new Map(); // by sample; finding the letters in a long one takes a while
  }

  // The drawing of a word with the harakat of its text, and how far they stick out on its left.
  add(drawing, word, seed) {
    const chance = new PythonRandom(crc32(`${word}|${seed}|harakat`));
    const room = Math.trunc(2.5 * this.unit + this.hand.stroke);
    const sheet = new Sheet(drawing.ink.padded(room, room), drawing.base + room, this);
    for (const { marks, place, move } of this.lettersWithMarks(drawing, word)) {
      const [a, b, c, d, e, f] = move;
      for (const stack of stacks(marks)) sheet.add(stack, place, [a, b, c + room, d, e, f + room], chance);
    }
    return { ink: sheet.ink, base: sheet.base, hangsOver: sheet.left - sheet.ink.columns(FAINT)[0] };
  }

  // Marks with the letter they belong to, from right to left.
  lettersWithMarks({ samples, moves }, word) {
    const marks = marksOf(word);
    const text = Array.from(clean(word));
    for (let i = 1; i < text.length; i++) {
      if (marks[i - 1].includes(FATHATAN) && text[i] === ALEF) {
        // Written over the alef by most people, whichever of the two letters has it in the text.
        marks[i - 1] = marks[i - 1].replace(FATHATAN, "");
        marks[i] = FATHATAN;
      }
    }
    const inOrder = orderOnPaper(text, this.hand.font.runsLeftToRight).map((i) => marks[i]);
    const found = [];
    let next = 0;
    samples.forEach((sample, number) => {
      const count = sample.letters.reduce((sum, one) => sum + Array.from(one.text).length, 0);
      const mine = inOrder.slice(next, (next += count));
      if (!mine.some(Boolean)) return;
      if (!this.places.has(sample)) this.places.set(sample, findLetters(sample, this.hand));
      const places = this.places.get(sample);
      mine.forEach((some, i) => some && found.push({ marks: some, place: places[i], move: moves[number] }));
    });
    return found;
  }
}

// The harakat of each letter of clean(word).
function marksOf(word) {
  const marks = [];
  for (const c of word.normalize("NFKC")) {
    if (HARAKAT.has(c) && marks.length) {
      if (!marks.at(-1).includes(c)) marks[marks.length - 1] += c;
    } else if (clean(c)) {
      marks.push("");
    }
  }
  return marks;
}

// What is drawn as one piece: a shadda carries its vowel, but a kasra stays below the letter.
function stacks(marks) {
  const below = [...marks].filter((c) => BELOW.includes(c)).join("");
  const others = [...marks].filter((c) => !BELOW.includes(c));
  const above = [...others.filter((c) => c === SHADDA), ...others.filter((c) => c !== SHADDA)].join("");
  return [above, below].filter(Boolean);
}

// The word while marks are added. Each finds the nearest free spot to where it belongs.
class Sheet {
  constructor(ink, base, pen) {
    this.ink = ink;
    this.base = base;
    this.pen = pen;
    this.highest = base - ROOM_ABOVE * pen.hand.lineHeight;
    this.lowest = base + ROOM_BELOW * pen.hand.lineHeight;
    [this.left, this.right] = ink.columns(FAINT);
    this.last = { above: Infinity, below: Infinity }; // middle of the last mark on each side
    this.clearance = Math.max(1, round(0.5 * pen.width));
  }

  // Draw one mark, or a shadda with its vowel, at its letter.
  add(marks, place, move, chance) {
    const { unit, width: pen } = this.pen;
    const isBelow = BELOW.includes(marks);
    const side = isBelow ? "below" : "above";
    const down = isBelow ? 1 : -1;
    const size = unit * chance.uniform(0.93, 1.07);
    const picture = drawMarks(marks, size, pen, chance.uniform(-0.1, 0.1));
    const [halfWidth, halfHeight] = [picture.width >> 1, picture.height >> 1];
    const edge = (isBelow ? place.bottoms : place.tops).map((point) => onSheet(point, move));
    const aimX = onSheet([place[side], this.base], move)[0] + chance.uniform(-0.1, 0.1) * unit;
    // Every spot near the letter: `x` and `y` are the middle of the mark.
    const reach = Math.trunc(1.6 * unit);
    const x = range(Math.max(halfWidth, Math.trunc(aimX) - reach), Math.min(this.ink.width - halfWidth, Math.trunc(aimX) + reach + 1));
    const limit = beside(edge, x, picture.width / 2, isBelow);
    if (!isBelow) {
      const bowl = percentile(edge.map((point) => point[1]), 10) + 0.3 * unit; // not down in the bowl of a ba
      limit.forEach((row, i) => (limit[i] = Math.min(row, bowl)));
    }
    const gap = picture.height / 2 + 0.6 * pen;
    const aimY = between(aimX, x, limit) + down * gap;
    const [first, last] = [aimY - 1.5 * unit, aimY + 1.5 * unit];
    const y = range(Math.max(halfHeight, Math.trunc(first)), Math.min(this.ink.height - halfHeight, Math.trunc(last) + 1));
    if (!x.length || !y.length) throw new CannotDraw("there is no room for a mark");

    const edgeX = edge.map((point) => point[0]);
    const [edgeLeft, edgeRight] = [Math.min(...edgeX), Math.max(...edgeX)];
    const costX = x.map((column) => {
      const sticksOut = Math.max(0, column + picture.width / 2 - this.right, this.left - (column - picture.width / 2));
      // Past the edge of its letter a mark soon seems to belong to the next one.
      const away = Math.max(0, column - edgeRight, edgeLeft - column);
      // Marks are read in the order of their letters, so each stands to the left of the one before.
      const tooEarly = Math.max(0, column - this.last[side] + 0.5 * unit);
      return ((column - aimX) / (0.6 * unit)) ** 2 + (away / (0.4 * unit)) ** 2 + 0.5 * (sticksOut / unit) ** 2 + (4 * tooEarly) / unit;
    });
    const costY = y.map((row) => {
      const outside = Math.max(0, this.highest - (row - picture.height / 2), row + picture.height / 2 - this.lowest);
      return (1.2 * Math.abs(row - aimY) + 8 * outside) / unit;
    });
    const wrongSide = (i, j) => (3 * Math.max(0, down * (limit[i] + down * gap - y[j]))) / unit; // beside or inside its own letter
    const [i, j] = cheapest(x.length, y.length, (i, j) => costX[i] + costY[j] + wrongSide(i, j), this.overlap(picture, x, y));
    this.ink.merge(picture, x[i] - halfWidth, y[j] - halfHeight);
    this.last[side] = x[i];
  }

  // Tells what it costs that a share of the mark would touch ink, for its middle at x[i] and y[j].
  overlap(picture, x, y) {
    const [left, top] = [x[0] - (picture.width >> 1), y[0] - (picture.height >> 1)];
    const [width, height] = [x.length + picture.width - 1, y.length + picture.height - 1];
    const around = this.ink.cut(left, top, Math.min(this.ink.width, left + width), Math.min(this.ink.height, top + height));
    const taken = widened(solidOf(around), around.width, around.height, this.clearance);
    const mark = [];
    picture.data.forEach((value, place) => {
      if (value > INK) mark.push(Math.floor(place / picture.width) * around.width + (place % picture.width));
    });
    return (i, j) => {
      const start = j * around.width + i;
      let count = 0;
      for (const place of mark) count += taken[start + place];
      return (30 * count) / mark.length;
    };
  }
}

// The spot with the lowest cost, the first one if several have it: rows first, as numpy's argmin. The second part of the
// cost takes long to find out, so only spots are asked about that could still win.
function cheapest(width, height, cost, slowCost) {
  const costs = new Float64Array(width * height);
  let likely = 0;
  for (let j = 0, place = 0; j < height; j++) {
    for (let i = 0; i < width; i++, place++) {
      costs[place] = cost(i, j);
      if (costs[place] < costs[likely]) likely = place;
    }
  }
  const full = (place) => costs[place] + slowCost(place % width, Math.floor(place / width));
  let [best, least] = [likely, full(likely)];
  for (let place = 0; place < costs.length; place++) {
    if (costs[place] > least) continue;
    const sum = full(place);
    if (sum < least || (sum === least && place < best)) [best, least] = [place, sum];
  }
  return [best % width, Math.floor(best / width)];
}

const range = (from, to) => Array.from({ length: Math.max(0, to - from) }, (_, i) => from + i);
const onSheet = ([x, y], [a, b, c, d, e, f]) => [a * x + b * y + c, d * x + e * y + f];

// The value at `place` on the line through the points (x, values); x goes up in steps of 1.
function between(place, x, values) {
  if (place <= x[0]) return values[0];
  if (place >= x.at(-1)) return values.at(-1);
  const i = Math.floor(place - x[0]);
  return values[i] + (values[i + 1] - values[i]) * (place - x[i]);
}

// The highest (or lowest) point of a letter's edge under (or over) a mark at each `x`.
function beside(edge, x, half, isBelow) {
  return x.map((column) => {
    let [found, nearest, distance] = [null, 0, Infinity];
    for (const [edgeX, edgeY] of edge) {
      const far = Math.abs(edgeX - column);
      if (far < distance) [nearest, distance] = [edgeY, far];
      if (far <= half && (found === null || (isBelow ? edgeY > found : edgeY < found))) found = edgeY;
    }
    return found ?? nearest;
  });
}

// A picture of marks, the first at the bottom.
function drawMarks(marks, unit, pen, turn) {
  const lines = [];
  let lift = 0;
  for (const mark of marks) {
    const heights = CURVES[mark].flat().map((point) => point[1]);
    let [highest, lowest] = [Math.min(...heights), Math.max(...heights)];
    // Closer than their boxes, because a slanted stroke leaves room under one end.
    const up = lines.length ? lowest - lift + 0.12 + pen / unit : 0;
    lift = highest - up;
    lines.push(...CURVES[mark].map((line) => moved(line, 0, -up)));
  }
  const [cos, sin] = [Math.cos(turn), Math.sin(turn)];
  const turned = lines.map((line) => line.map(([x, y]) => [(x * cos - y * sin) * unit, (x * sin + y * cos) * unit]));
  const all = turned.flat();
  const [low, size] = [[], []];
  for (const axis of [0, 1]) {
    const values = all.map((point) => point[axis]);
    low[axis] = Math.min(...values) - pen / 2 - 1;
    size[axis] = Math.ceil(Math.max(...values) + pen / 2 + 1 - low[axis]);
  }
  const [width, height] = size;
  const big = new Shape(width * LARGER, height * LARGER, new Uint8Array(width * height * LARGER ** 2));
  for (const line of turned) {
    const points = line.map(([x, y]) => [round((x - low[0]) * LARGER), round((y - low[1]) * LARGER)]);
    thickPath(big, points, Math.max(1, round(pen * LARGER)));
  }
  return shrink(big, width, height);
}

// A Catmull-Rom curve through the points.
function smooth(points) {
  const p = [points[0], ...points, points.at(-1)];
  const curve = [];
  for (let i = 0; i + 3 < p.length; i++) {
    for (let step = 0; step < 12; step++) {
      const t = step * (1 / 12);
      curve.push([0, 1].map((axis) => {
        const [a, b, c, d] = [p[i][axis], p[i + 1][axis], p[i + 2][axis], p[i + 3][axis]];
        const [bend, twist] = [2 * a - 5 * b + 4 * c - d, 3 * b - a - 3 * c + d];
        return (2 * b + (c - a) * t + bend * t ** 2 + twist * t ** 3) / 2;
      }));
    }
  }
  return [...curve, points.at(-1)];
}

// --- Where the letters of a sample are, in its pixels: { tops, bottoms, above, below }. `tops` and `bottoms` are points
// along the edges of its ink, dots included; `above` and `below` the columns where a mark belongs.

function findLetters(sample, hand) {
  const { ink } = sample;
  const solid = { width: ink.width, height: ink.height, data: solidOf(ink) };
  const columns = ink.columns(INK) ?? [0, 0];
  const ends = splitRun(sample, solid, hand);
  const { letters, base } = sample;
  return letters.flatMap((one, number) => {
    // Dots and tails that hang past the joint belong to the letter at that end.
    const left = number === letters.length - 1 ? columns[0] : ends[number + 1];
    const right = number === 0 ? columns[1] + 1 : ends[number];
    const [first, second] = Array.from(one.text);
    if (!second) return [placeOf(solid, left, right, base, hand, first)];
    const middle = Math.floor((left + right) / 2); // lam-alef: the lam is the stroke on the right
    return [placeOf(solid, middle, right, base, hand, first), placeOf(solid, left, middle, base, hand, second)];
  });
}

function placeOf({ data, width, height }, left, right, base, hand, text) {
  right = Math.max(right, left + 1);
  const [tops, bottoms] = [[], []];
  for (let x = left; x < Math.min(right, width); x++) {
    let [top, bottom] = [0, height - 1];
    while (top < height && !data[top * width + x]) top++;
    if (top === height) continue;
    while (!data[bottom * width + x]) bottom--;
    tops.push([x, top]);
    bottoms.push([x, bottom]);
  }
  if (!tops.length) {
    const middle = (left + right) / 2;
    return { tops: [[middle, base]], bottoms: [[middle, base]], above: middle, below: middle };
  }
  const middleOf = (points) => {
    const some = points.length ? points : tops;
    return (some[0][0] + some.at(-1)[0]) / 2;
  };
  let above;
  if (STEMS.includes(text)) {
    const highest = Math.min(...tops.map((point) => point[1]));
    const tip = tops.filter((point) => point[1] <= highest + hand.stroke);
    above = tip.reduce((sum, point) => sum + point[0], 0) / tip.length;
  } else {
    // Tails under the line do not count: the mark of a ra or a mim sits over its head.
    above = middleOf(tops.filter((point) => point[1] < base + 0.5 * hand.stroke));
  }
  // The arm of a kaf reaches far to the side, high over the line: nothing belongs under it.
  const below = middleOf(bottoms.filter((point) => point[1] > base - 2 * hand.stroke));
  return { tops, bottoms, above, below };
}

// Columns where the letters of a run end, from its right edge to its left edge. Chosen together (dynamic programming):
// each letter about as wide as in the base font, its dots inside it, and the cuts through thin strokes.
function splitRun({ letters, rightPad, leftPad, base }, solid, hand) {
  const [right, left] = [solid.width - rightPad, leftPad];
  if (letters.length === 1) return [right, left];
  const span = right - left;
  const widths = letters.map((one) => hand.font.size(one).width);
  const scale = span / widths.reduce((sum, width) => sum + width, 0);
  const usual = widths.map((width) => width * scale);
  const dots = dotsOf(solid, base);
  const cuts = placesToCut(span, Math.max(letters.length + 1, Math.floor(span / 2)));
  const atCut = cuts.map((cut, i) => {
    if (i === 0 || i === cuts.length - 1) return 0;
    const column = right - 1 - Math.min(cut, span - 1);
    let ink = 0;
    for (let y = 0; y < solid.height; y++) ink += solid.data[y * solid.width + column];
    return 0.5 * Math.min(4, Math.abs(ink / hand.stroke - 1));
  });
  let best = cuts.map((cut) => (cut === 0 ? 0 : Infinity));
  const before = letters.map((one, number) => {
    const wide = usual[number];
    const [total, from] = [cuts.map(() => Infinity), cuts.map(() => 0)];
    for (let i = 0; i < cuts.length; i++) {
      if (best[i] === Infinity) continue;
      for (let j = i + 1; j < cuts.length; j++) {
        let cost = ((cuts[j] - cuts[i] - wide) / (0.35 * wide + hand.stroke)) ** 2;
        let fits = 0;
        for (const { column, side } of dots) {
          const isInside = cuts[i] <= right - column && right - column < cuts[j];
          if (!isInside) continue;
          if (side === one.side) fits++;
          else cost += 1.5;
        }
        if (!fits && one.side) cost += 2;
        const sum = best[i] + cost + atCut[j];
        if (sum < total[j]) [total[j], from[j]] = [sum, i];
      }
    }
    best = total;
    return from;
  });
  const ends = [cuts.length - 1];
  for (const step of before.reverse()) ends.push(step[ends.at(-1)]);
  return ends.reverse().map((end) => right - cuts[end]);
}

// Whole numbers from 0 to `span`, about evenly spread, each once.
function placesToCut(span, count) {
  const step = span / (count - 1);
  const cuts = Array.from({ length: count }, (_, i) => (i === count - 1 ? span : Math.trunc(i * step)));
  return cuts.filter((cut, i) => cut !== cuts[i - 1]);
}

// Column and side of each dot or hamza of a run: the pieces apart from its body.
function dotsOf({ data, width, height }, base) {
  const found = pieces(data, width, height);
  const body = found.reduce((largest, piece) => (piece.size > (largest?.size ?? 0) ? piece : largest), null);
  return found.filter((piece) => piece !== body).map(({ x, y }) => ({ column: x, side: y < base ? "above" : "below" }));
}
