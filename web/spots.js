// Where a place in the text is on the screen, and the other way round.
//
// A spot is one word, or one empty line, with its box and the ruled line it stands on. All positions are
// relative to the writing, which holds the cursor and the selection too.
import { isLine, placesOf, tokenAt } from "./tokens.js";

const MIDDLE = 0.2; // how far the middle of the letters is above the ruled line, in writing sizes
const BELOW = 0.3; // roughly the part of a word's box that is below the line
const NEAR = 4; // ruled lines to look at above and below; a title and empty lines take several

export class Spots {
  constructor(paper) {
    this.paper = paper;
    this.tokens = paper.tokens;
    this.places = placesOf(paper.tokens);
    this.origin = paper.writing.getBoundingClientRect();
    this.pitch = paper.pitch();
    this.first = paper.firstBaseline();
    this.size = parseFloat(getComputedStyle(paper.writing).fontSize) / 0.42; // as in style.css
  }

  get end() {
    return this.places.ends.at(-1);
  }

  // The ruled line that a box stands on.
  baselineOf(box) {
    const guess = box.bottom - BELOW * box.height - this.origin.top;
    return this.first + Math.round((guess - this.first) / this.pitch) * this.pitch;
  }

  // The cursor at a place in the text.
  cursorAt(offset) {
    const index = tokenAt(this.tokens, this.places, offset);
    const token = this.tokens[index];
    const { title } = this.tokens.slice(0, index + 1).findLast(isLine);
    const box = isLine(token) ? token.mark.getBoundingClientRect() : token.boxAt(offset - this.places.starts[index]);
    const baseline = isLine(token) ? box.bottom - this.origin.top : this.baselineOf(box);
    return { x: box.left - this.origin.left, baseline, title };
  }

  // All spots around a height on the page, in reading order.
  around(y, reach = NEAR * this.pitch) {
    const spots = [];
    let isNear = false;
    this.tokens.forEach((token, index) => {
      if (isLine(token)) {
        const box = token.element.getBoundingClientRect();
        isNear = box.bottom - this.origin.top >= y - reach && box.top - this.origin.top <= y + reach;
        if (!isNear || (this.tokens[index + 1] && !isLine(this.tokens[index + 1]))) return;
        const mark = token.mark.getBoundingClientRect();
        const x = mark.left - this.origin.left;
        spots.push({ index, left: x, right: x, baseline: mark.bottom - this.origin.top });
      } else if (isNear && token.text) {
        const box = token.element.getBoundingClientRect();
        const left = box.left - this.origin.left;
        spots.push({ index, left, right: left + box.width, baseline: this.baselineOf(box) });
      }
    });
    return spots;
  }

  // The place in the text nearest to a point. `word` is the word under the point, if there is one.
  nearest(x, y) {
    const wanted = y + MIDDLE * this.size;
    let spots = this.around(y);
    if (!spots.length) spots = this.around(y, Infinity);
    if (!spots.length) return { offset: this.end, word: null };
    const distance = (spot) => Math.abs(spot.baseline - wanted);
    const best = spots.reduce((one, other) => (distance(other) < distance(one) ? other : one));
    return this.nearestInRow(spots.filter((spot) => spot.baseline === best.baseline), x);
  }

  nearestInRow(row, x) {
    const distance = ({ left, right }) => Math.max(left - x, x - right, 0);
    const { index } = row.reduce((one, other) => (distance(other) < distance(one) ? other : one));
    const token = this.tokens[index];
    const start = this.places.starts[index];
    if (isLine(token)) return { offset: start, word: null };
    const gapTo = (i) => Math.abs(token.boxAt(i).left - this.origin.left - x);
    const offset = start + token.stops().reduce((one, other) => (gapTo(other) < gapTo(one) ? other : one));
    const isInside = distance(row.find((spot) => spot.index === index)) === 0;
    return { offset, word: isInside ? { start, end: this.places.ends[index] } : null };
  }

  // The place one or more ruled lines above (step < 0) or below, as near as possible to x.
  vertical(offset, step, x) {
    const { baseline } = this.cursorAt(offset);
    const wanted = baseline + step * this.pitch;
    const reach = Math.abs(wanted - baseline) + NEAR * this.pitch;
    const beyond = this.around(baseline, reach).filter((spot) =>
      (spot.baseline - baseline) * Math.sign(step) > this.pitch / 2);
    if (!beyond.length) return step < 0 ? 0 : this.end;
    const distance = (spot) => Math.abs(spot.baseline - wanted);
    const best = beyond.reduce((one, other) => (distance(other) < distance(one) ? other : one));
    return this.nearestInRow(beyond.filter((spot) => spot.baseline === best.baseline), x).offset;
  }

  // The first or last place of the visible line that the cursor is in.
  rowEnd(offset, isStart) {
    const { baseline } = this.cursorAt(offset);
    const row = this.around(baseline).filter((spot) => Math.abs(spot.baseline - baseline) < 1);
    if (!row.length) return offset;
    return isStart ? this.places.starts[row[0].index] : this.places.ends[row.at(-1).index];
  }

  // The words that a part of the text touches, as one part.
  wholeWords(start, end) {
    const { starts, ends } = this.places;
    return { start: starts[tokenAt(this.tokens, this.places, start)], end: ends[tokenAt(this.tokens, this.places, end)] };
  }

  // Boxes that cover a part of the text, one for each run of words on a ruled line.
  boxes(start, end) {
    const pieces = [];
    const { starts, ends } = this.places;
    const last = tokenAt(this.tokens, this.places, end);
    let title = this.cursorAt(start).title;
    for (let i = tokenAt(this.tokens, this.places, start); i <= last; i++) {
      const token = this.tokens[i];
      const from = Math.max(start, starts[i]);
      const to = Math.min(end, ends[i]);
      if (isLine(token)) {
        title = token.title;
        if (this.tokens[i + 1] && !isLine(this.tokens[i + 1])) continue; // not empty
        const mark = token.mark.getBoundingClientRect();
        const right = mark.left - this.origin.left;
        pieces.push({ left: right - 6, right: right + 6, baseline: mark.bottom - this.origin.top, title });
      } else if (from < to) {
        const [one, other] = [this.edge(i, from - starts[i]), this.edge(i, to - starts[i])];
        const baseline = this.baselineOf(token.element.getBoundingClientRect());
        pieces.push({ left: Math.min(one, other), right: Math.max(one, other), baseline, title });
      }
    }
    return this.joined(pieces);
  }

  edge(index, letter) {
    return this.tokens[index].boxAt(letter).left - this.origin.left;
  }

  joined(pieces) {
    const boxes = [];
    for (const piece of pieces.sort((one, other) => one.baseline - other.baseline || one.left - other.left)) {
      const last = boxes.at(-1);
      if (last && last.baseline === piece.baseline && piece.left - last.right < this.size * 0.5) {
        last.right = Math.max(last.right, piece.right);
      } else {
        boxes.push(piece);
      }
    }
    return boxes;
  }
}
