// Pictures of ink, and the few functions of OpenCV that drawing needs. Each gives what version 5.1 of OpenCV gives in
// Python, pixel by pixel; tests/engine/test_ink.py compares them.
import { round } from "../like-python.js";

const { fround } = Math; // the precision that OpenCV and numpy use for ink

export const INK = fround(0.35); // ink level that counts as "the pen touched here"
export const FAINT = fround(0.02); // paler ink cannot be seen

// One channel, row by row. Ink is a Float32Array from 0 to 1; pictures that are drawn larger first are bytes.
export class Shape {
  constructor(width, height, data = new Float32Array(width * height)) {
    this.width = width;
    this.height = height;
    this.data = data;
  }

  // The same shape with empty rows and columns around it.
  padded(rows, columns) {
    const result = new Shape(this.width + 2 * columns, this.height + 2 * rows);
    result.merge(this, columns, rows);
    return result;
  }

  // The part from `left` up to `right` and from `top` up to `bottom`.
  cut(left, top, right, bottom) {
    const result = new Shape(right - left, bottom - top);
    for (let y = top; y < bottom; y++) {
      const start = y * this.width;
      result.data.set(this.data.subarray(start + left, start + right), (y - top) * result.width);
    }
    return result;
  }

  // Put other ink on this one: the darker of the two stays.
  merge(other, left, top) {
    for (let y = 0; y < other.height; y++) {
      let to = (y + top) * this.width + left;
      let from = y * other.width;
      for (const end = from + other.width; from < end; from++, to++) {
        if (other.data[from] > this.data[to]) this.data[to] = other.data[from];
      }
    }
  }

  // First and last column with more ink than `level`, or null.
  columns(level) {
    let [first, last] = [this.width, -1];
    for (let y = 0; y < this.height; y++) {
      const start = y * this.width;
      for (let x = 0; x < first; x++) if (this.data[start + x] > level) first = x;
      for (let x = this.width - 1; x > last; x--) if (this.data[start + x] > level) last = x;
    }
    return last < 0 ? null : [first, last];
  }

  // First and last row with more ink than `level`, or null.
  rows(level) {
    let first = this.data.findIndex((value) => value > level);
    if (first < 0) return null;
    let last = this.data.length - 1;
    while (!(this.data[last] > level)) last--;
    return [first, last].map((place) => Math.floor(place / this.width));
  }
}

// 1 where the pen touched, else 0.
export function solidOf({ data }) {
  const solid = new Uint8Array(data.length);
  for (let place = 0; place < data.length; place++) if (data[place] > INK) solid[place] = 1;
  return solid;
}

// The value between four pixels; outside the picture there is no ink.
function between(ink, x, y) {
  const { data, width, height } = ink;
  const [left, top] = [Math.floor(x), Math.floor(y)];
  if (left < -1 || top < -1 || left >= width || top >= height) return 0;
  const [right, low] = [x - left, y - top];
  const place = top * width + left;
  const [hasLeft, hasRight] = [left >= 0, left + 1 < width];
  let [above, below] = [0, 0];
  if (top >= 0) above = (hasLeft ? data[place] * (1 - right) : 0) + (hasRight ? data[place + 1] * right : 0);
  if (top + 1 < height) {
    below = (hasLeft ? data[place + width] * (1 - right) : 0) + (hasRight ? data[place + width + 1] * right : 0);
  }
  return above * (1 - low) + below * low;
}

// cv2.warpAffine for a change of size and slant: x' = wide * x + slant * y + shift, y' = tall * y.
export function lean(ink, wide, slant, shift, tall, width, height) {
  const result = new Shape(width, height);
  for (let y = 0; y < height; y++) {
    const fromY = y / tall;
    const start = (-slant * fromY - shift) / wide;
    for (let x = 0; x < width; x++) result.data[y * width + x] = between(ink, x / wide + start, fromY);
  }
  return result;
}

// cv2.remap when only the rows move: `rows` holds for each pixel the row that its ink comes from.
export function moveRows(ink, rows) {
  const { data, width, height } = ink;
  const result = new Shape(width, height);
  for (let place = 0; place < rows.length; place++) {
    const top = Math.floor(rows[place]);
    if (top < -1 || top >= height) continue;
    const low = rows[place] - top;
    const from = top * width + (place % width);
    result.data[place] = (top >= 0 ? data[from] * (1 - low) : 0) + (top + 1 < height ? data[from + width] * low : 0);
  }
  return result;
}

// cv2.resize with INTER_AREA to a smaller size, from bytes to ink. Rounded at every step as OpenCV does:
// one step of 255 decides whether a pixel counts as ink, and so where a mark goes.
export function shrink(big, width, height) {
  const [across, down] = [shares(big.width, width), shares(big.height, height)];
  const result = new Shape(width, height);
  const sums = new Float32Array(width);
  for (let y = 0; y < height; y++) {
    sums.fill(0);
    for (let j = down.starts[y]; j < down.starts[y + 1]; j++) {
      const start = down.pixels[j] * big.width;
      for (let x = 0, i = 0; x < width; x++) {
        let sum = 0;
        for (const end = across.starts[x + 1]; i < end; i++) sum = fround(sum + fround(big.data[start + across.pixels[i]] * across.parts[i]));
        sums[x] += fround(sum * down.parts[j]);
      }
    }
    for (let x = 0; x < width; x++) result.data[y * width + x] = Math.min(255, round(sums[x])) / 255;
  }
  return result;
}

// Which old pixels each new one covers, and how much of it each of them is. Those of the new pixel `i` stand from
// starts[i] up to starts[i + 1].
function shares(from, to) {
  const scale = from / to;
  const starts = new Uint32Array(to + 1);
  const pixels = new Uint32Array(to * (Math.ceil(scale) + 2));
  const parts = new Float32Array(pixels.length);
  let count = 0;
  const add = (pixel, part) => {
    pixels[count] = pixel;
    parts[count++] = part;
  };
  for (let place = 0; place < to; place++) {
    const [start, end] = [place * scale, (place + 1) * scale];
    const whole = Math.min(scale, from - start);
    const last = Math.min(Math.floor(end), from - 1);
    const first = Math.min(Math.ceil(start), last);
    if (first - start > 1e-3) add(first - 1, (first - start) / whole);
    for (let pixel = first; pixel < last; pixel++) add(pixel, 1 / whole);
    if (end - last > 1e-3) add(last, Math.min(end - last, 1, whole) / whole);
    starts[place + 1] = count;
  }
  return { starts, pixels, parts };
}

// --- Lines. OpenCV counts in steps of 1/65536 pixel, and so does this.

const ONE = 65536;
const HALF = ONE / 2;
const whole = (number) => Math.floor((number + HALF) / ONE);

// cv2.line with a pen wider than one pixel: a box with a round end on both sides.
export function thickLine(big, [x0, y0], [x1, y1], pen) {
  const [dx, dy] = [x0 - x1, y1 - y0];
  const length = Math.sqrt(dx * dx + dy * dy);
  const radius = (pen * ONE) / 2;
  if (length > 0) {
    const reach = (radius + (pen % 2) * HALF) / length;
    const [sideX, sideY] = [round(dy * reach), round(dx * reach)];
    const [ax, ay, bx, by] = [x0 * ONE, y0 * ONE, x1 * ONE, y1 * ONE];
    fillBox(big, [[ax + sideX, ay + sideY], [ax - sideX, ay - sideY], [bx - sideX, by - sideY], [bx + sideX, by + sideY]]);
  }
  disc(big, x0, y0, whole(radius));
  disc(big, x1, y1, whole(radius));
}

// cv2.polylines for an open line.
export function thickPath(big, points, pen) {
  for (let i = 1; i < points.length; i++) thickLine(big, points[i - 1], points[i], pen);
}

// cv2.circle, filled.
export function disc(big, x, y, radius) {
  let [error, dx, dy, plus, minus] = [0, radius, 0, 1, 2 * radius - 1];
  while (dx >= dy) {
    fillRow(big, y - dy, x - dx, x + dx);
    fillRow(big, y + dy, x - dx, x + dx);
    fillRow(big, y - dx, x - dy, x + dy);
    fillRow(big, y + dx, x - dy, x + dy);
    dy++;
    error += plus;
    plus += 2;
    if (error > 0) {
      error -= minus;
      dx--;
      minus -= 2;
    }
  }
}

function fillRow(big, y, left, right) {
  if (y < 0 || y >= big.height || right < 0 || left >= big.width) return;
  const start = y * big.width;
  big.data.fill(255, start + Math.max(0, left), start + Math.min(big.width - 1, right) + 1);
}

function dot(big, x, y) {
  if (x >= 0 && x < big.width && y >= 0 && y < big.height) big.data[y * big.width + x] = 255;
}

// FillConvexPoly of OpenCV: the outline, then row by row between the left and the right side.
function fillBox(big, corners) {
  corners.forEach((corner, i) => thinLine(big, corners.at(i - 1), corner));
  const count = corners.length;
  const heights = corners.map(([, y]) => y);
  const top = heights.indexOf(Math.min(...heights));
  const lastRow = Math.min(whole(Math.max(...heights)), big.height - 1);
  let y = whole(heights[top]);
  const sides = [1, count - 1].map((step) => ({ corner: top, step, x: -ONE, slope: 0, end: y }));
  let edges = count;
  for (; y <= lastRow; y++) {
    for (const side of sides) {
      if (y < side.end) continue;
      let from = side.corner;
      let to = (from + side.step) % count;
      while (edges-- > 0) {
        const end = whole(corners[to][1]);
        if (end > y) {
          const rows = end - y;
          side.x = corners[from][0];
          side.slope = Math.trunc(((corners[to][0] - side.x) * 2 + rows) / (2 * rows));
          side.end = end;
          side.corner = to;
          break;
        }
        from = to;
        to = (to + side.step) % count;
      }
    }
    if (edges < 0) break;
    const [left, right] = [sides[0].x, sides[1].x].sort((a, b) => a - b);
    fillRow(big, y, whole(left), whole(right));
    for (const side of sides) side.x += side.slope;
  }
}

// Line2 of OpenCV: one pixel wide, between two points that lie between pixels.
function thinLine(big, [x0, y0], [x1, y1]) {
  const [across, down] = [Math.abs(x1 - x0), Math.abs(y1 - y0)];
  const isFlat = across > down;
  if (isFlat ? x1 < x0 : y1 < y0) [x0, y0, x1, y1] = [x1, y1, x0, y0];
  dot(big, whole(x1), whole(y1));
  if (isFlat) {
    const slope = Math.trunc(((y1 - y0) * ONE) / (across | 1));
    let y = y0 + HALF;
    const first = whole(x0);
    for (let x = first, last = first + Math.floor((x1 - x0) / ONE); x <= last; x++, y += slope) dot(big, x, Math.floor(y / ONE));
  } else {
    const slope = Math.trunc(((x1 - x0) * ONE) / (down | 1));
    let x = x0 + HALF;
    const first = whole(y0);
    for (let y = first, last = first + Math.floor((y1 - y0) / ONE); y <= last; y++, x += slope) dot(big, Math.floor(x / ONE), y);
  }
}

// --- Pieces

// The pieces of a shape, as cv2.connectedComponentsWithStats finds them with 8 neighbours: size and middle of each.
export function pieces(solid, width, height) {
  const seen = new Uint8Array(solid.length);
  const found = [];
  const open = [];
  for (let start = 0; start < solid.length; start++) {
    if (!solid[start] || seen[start]) continue;
    let [size, sumX, sumY] = [0, 0, 0];
    seen[start] = 1;
    open.push(start);
    while (open.length) {
      const place = open.pop();
      const [x, y] = [place % width, Math.floor(place / width)];
      size++;
      sumX += x;
      sumY += y;
      for (let row = Math.max(0, y - 1); row <= Math.min(height - 1, y + 1); row++) {
        for (let column = Math.max(0, x - 1); column <= Math.min(width - 1, x + 1); column++) {
          const next = row * width + column;
          if (!solid[next] || seen[next]) continue;
          seen[next] = 1;
          open.push(next);
        }
      }
    }
    found.push({ size, x: sumX / size, y: sumY / size });
  }
  return found;
}

// cv2.dilate of a mask with a round pen of this radius.
export function widened(mask, width, height, radius) {
  const reach = Array.from({ length: 2 * radius + 1 }, (_, i) =>
    round(radius * Math.sqrt((radius ** 2 - (i - radius) ** 2) / radius ** 2)));
  const result = new Uint8Array(mask.length);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (!mask[y * width + x]) continue;
      for (let row = Math.max(0, y - radius); row <= Math.min(height - 1, y + radius); row++) {
        const side = reach[row - y + radius];
        result.fill(1, row * width + Math.max(0, x - side), row * width + Math.min(width - 1, x + side) + 1);
      }
    }
  }
  return result;
}
