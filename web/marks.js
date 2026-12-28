// The painted cursor and selection, the box around a word that is being corrected, and the place of the
// invisible text field, which always stands at the cursor.
import { Spots } from "./spots.js";
import { isLine } from "./tokens.js";

const TALL = { above: 0.5, below: 0.16 }; // the cursor around the ruled line, in writing sizes
const TITLE_SIZE = 1.5; // the same as --larger in style.css

export class Marks {
  constructor(editor) {
    this.editor = editor;
    this.mustShowCursor = false; // scroll to the cursor, after the user has moved it or typed
    this.boxes = document.createElement("div");
    this.boxes.className = "marks";
    this.cursor = document.createElement("div");
    this.cursor.className = "cursor";
    editor.paper.writing.prepend(this.boxes);
    editor.paper.writing.append(this.cursor, editor.field);
  }

  paint() {
    this.painting ??= requestAnimationFrame(() => this.paintNow());
  }

  paintNow() {
    cancelAnimationFrame(this.painting);
    this.painting = null;
    this.holdSpaceOpen();
    const { isEditing, selection: { start, end }, box } = this.editor;
    this.cursor.hidden = !isEditing || start !== end;
    if (!isEditing) {
      this.boxes.replaceChildren();
      return; // measuring takes time, which live words need
    }
    const { spots, top, bottom } = this.placeCursor();
    const marks = start < end ? this.boxesFor(spots, start, end, "selected") : [];
    if (box) marks.push(...this.boxesFor(spots, box.start, box.end, "correcting"));
    this.boxes.replaceChildren(...marks);
    if (this.mustShowCursor) this.showCursor(top, bottom);
    this.mustShowCursor = false;
  }

  // Also puts the text field there, so that a phone shows that part of the page when it opens the keyboard.
  placeCursor() {
    const spots = new Spots(this.editor.paper);
    const cursor = spots.cursorAt(this.editor.head);
    const tall = spots.size * (cursor.title ? TITLE_SIZE : 1);
    const top = cursor.baseline - TALL.above * tall;
    const height = (TALL.above + TALL.below) * tall;
    for (const element of [this.cursor, this.editor.field]) {
      Object.assign(element.style, { left: `${cursor.x}px`, top: `${top}px`, height: `${height}px` });
    }
    this.cursor.getAnimations().forEach((blinking) => (blinking.currentTime = 0));
    return { spots, top, bottom: top + height };
  }

  boxesFor(spots, start, end, name) {
    return spots.boxes(start, end).map(({ left, right, baseline, title }) => {
      const mark = document.createElement("div");
      const tall = spots.size * (title ? TITLE_SIZE : 1);
      mark.className = name;
      Object.assign(mark.style, {
        left: `${left - 4}px`, width: `${right - left + 8}px`,
        top: `${baseline - (TALL.above + 0.05) * tall}px`, height: `${(TALL.above + TALL.below + 0.12) * tall}px`,
      });
      return mark;
    });
  }

  // An extra space only takes room while the cursor is in it.
  holdSpaceOpen() {
    const word = this.editor.isEditing ? this.editor.wordAtCursor() : null;
    const gap = word && !isLine(word) && !word.text ? word : null;
    if (gap === this.gap) return;
    this.gap?.holdOpen(false);
    gap?.holdOpen(true);
    this.gap = gap;
  }

  // Scroll no further than needed.
  showCursor(top, bottom) {
    const { sheet } = this.editor.paper;
    const free = sheet.clientHeight - (parseFloat(getComputedStyle(sheet).scrollPaddingBottom) || 0);
    if (top < sheet.scrollTop) sheet.scrollTop = top - 8;
    else if (bottom > sheet.scrollTop + free) sheet.scrollTop = bottom + 8 - free;
  }
}
