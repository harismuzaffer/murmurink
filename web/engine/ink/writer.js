// One person's handwriting, ready to write any word: a port of ImitatedHand in khatt/handwriting/imitation.py.
import { PythonRandom, clip, crc32, hasSpace, length, percentile } from "../like-python.js";
import { CannotDraw, drawWord, trim } from "./drawing.js";
import { Hand } from "./hand.js";
import { isWritable, letter } from "./letters.js";
import { HarakatPen, hasHarakat, withoutHarakat } from "./marks.js";

const LONGEST_WORD = 60; // as in khatt/server/inker.py
const PREPARED = "0123456789٠١٢٣٤٥٦٧٨٩.،؟!:؛()\"-";

export class Writer {
  // `profile` comes from readProfile(), `font` is a BaseLetters.
  constructor(profile, font) {
    this.hand = new Hand(profile, font);
    this.pen = new HarakatPen(this.hand);
    this.unprepared = [
      ...[...this.hand.samples.values()].flat().filter(({ isDrawn }) => isDrawn === false).map(({ letters }) => letters),
      ...Array.from(PREPARED, (sign) => [letter(sign, false, false)]),
    ];
  }

  // Draws one more letter of the base font ahead of time, because ten new digits in one number would take too long.
  // Returns whether there are more. To be called when there is nothing else to do.
  prepare() {
    const letters = this.unprepared.pop();
    if (letters) this.hand.options(letters);
    return this.unprepared.length > 0;
  }

  // The ink of a word and what the page needs to place it, in ink pixels: { ink, baseline, advance }. Null for a word
  // that a handwriting cannot write; it is then shown in a ready-made style.
  draw(word, seed) {
    if (!word || length(word) > LONGEST_WORD || hasSpace(word) || !isWritable(word, this.hand.language)) return null;
    try {
      return this.write(word, seed);
    } catch (error) {
      if (error instanceof CannotDraw) return null;
      throw error;
    }
  }

  write(word, seed) {
    const drawing = drawWord(this.hand, word, seed);
    let drawn = trim(drawing);
    let hangsOver = 0; // columns of a mark that reaches over the space after the word
    if (hasHarakat(word)) {
      const marked = this.pen.add(drawing, word, seed);
      hangsOver = marked.hangsOver;
      drawn = trim(marked);
    }
    // The letters stay where they are when their harakat arrive.
    const { lift, room } = this.stray(withoutHarakat(word), seed);
    return { ink: drawn.ink, baseline: drawn.base + lift, advance: drawn.ink.width - hangsOver + room };
  }

  // How far this word sits off the line, and how much its space differs from the usual one.
  stray(word, seed) {
    const { sway, gaps, stroke } = this.hand;
    const chance = new PythonRandom(crc32(`${word}|${seed}|stray`));
    const lift = clip(chance.gauss(0, sway), -2 * sway, 2 * sway);
    if (gaps.word.length < 8) return { lift, room: 0 };
    const [low, usual, high] = [20, 50, 80].map((percent) => percentile(gaps.word, percent));
    // Only a part of the difference, because words must never seem to join.
    return { lift, room: 0.6 * clip(chance.uniform(low, high) - usual, -2 * stroke, 4 * stroke) };
  }
}
