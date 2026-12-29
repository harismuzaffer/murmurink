// Mouse and finger on the text. A click on a word opens it for correction, a second click puts the cursor
// inside it, and a click between words puts the cursor there. Dragging selects; a finger first has to rest
// on a word for a moment, because dragging a finger scrolls.
import { Spots } from "./spots.js";

const DRAG = 5; // px before a press counts as dragging
const REST = 450; // ms
const SAME_PRESS = 100; // ms; browsers differ in whether they close a menu before or after telling of the press

export class Pointer {
  constructor(editor, writing) {
    this.editor = editor;
    this.writing = writing;
    this.from = null; // {x, y, word, offset}: where a selection by dragging starts
    this.isDragging = false;
    this.menuClosed = -Infinity; // when
    this.closesMenu = false; // the press is only meant to close a menu
    document.addEventListener("beforetoggle", (event) => this.onMenu(event), true); // it does not bubble
    writing.addEventListener("mousedown", (event) => this.onMouseDown(event));
    writing.addEventListener("pointerdown", (event) => this.onDown(event));
    writing.addEventListener("pointermove", (event) => this.onMove(event));
    writing.addEventListener("pointerup", () => this.onUp());
    writing.addEventListener("pointercancel", () => this.onUp());
    writing.addEventListener("click", (event) => this.onClick(event));
    writing.addEventListener("touchmove", (event) => this.isDragging && event.preventDefault(), { passive: false });
    writing.addEventListener("contextmenu", (event) => this.isTouch && event.preventDefault());
  }

  // What is under the pointer. Null for a word that is still being recognised.
  find({ clientX, clientY, target }) {
    if (target.closest?.(".newest")) return null;
    const area = this.writing.getBoundingClientRect();
    return new Spots(this.editor.paper).nearest(clientX - area.left, clientY - area.top);
  }

  // Whoever opens a menu or a dialog has finished editing. Otherwise the browser would go back to the text when it
  // closes, and a phone would show its keyboard each time.
  onMenu({ target, newState }) {
    if (!target.matches(".menu, dialog")) return;
    if (newState === "open") this.editor.leave();
    else if (target.matches(".menu")) this.menuClosed = performance.now(); // a press beside a dialog does not close it
  }

  // The text field keeps the keyboard, and the browser must not start a selection of its own.
  onMouseDown(event) {
    if (event.target === this.editor.field) return;
    event.preventDefault();
    if (event.button === 2) this.offerMenu(event);
  }

  onDown(event) {
    this.isDragging = false;
    this.closesMenu = Boolean(document.querySelector(".menu:popover-open")) || performance.now() - this.menuClosed < SAME_PRESS;
    if (this.closesMenu) return;
    this.isTouch = event.pointerType === "touch";
    this.from = event.button === 0 && !event.shiftKey && this.find(event);
    if (!this.from) return;
    Object.assign(this.from, { x: event.clientX, y: event.clientY });
    if (this.isTouch && this.from.word) this.resting = setTimeout(() => this.startDragging(event), REST);
  }

  startDragging({ pointerId }) {
    const { word, offset } = this.from;
    this.isDragging = true;
    this.writing.setPointerCapture(pointerId);
    this.editor.box = null;
    this.editor.isTyping = false;
    if (this.isTouch) this.editor.select(word.start, word.end);
    else this.editor.select(offset);
    this.editor.focus();
    this.editor.onMoved();
  }

  onMove(event) {
    if (!this.from) return;
    const isFar = Math.hypot(event.clientX - this.from.x, event.clientY - this.from.y) > DRAG;
    if (!this.isDragging && isFar) {
      if (this.isTouch) this.onUp(); // it scrolls
      else this.startDragging(event);
    }
    if (this.isDragging && isFar) this.selectTo(this.find(event));
  }

  // Inside one word letters can be selected, beyond it only whole words.
  selectTo(to) {
    if (!to) return;
    const { offset, word } = this.from;
    const isInside = word && !this.isTouch && to.offset >= word.start && to.offset <= word.end;
    if (isInside) this.editor.select(offset, to.offset);
    else this.selectWords(word?.start ?? offset, word?.end ?? offset, to);
    this.editor.marks.mustShowCursor = true; // dragging beyond the edge scrolls
    this.editor.onMoved();
  }

  // Select from one word to another, in either direction.
  selectWords(start, end, { offset, word }) {
    if (offset < start) this.editor.select(end, word?.start ?? offset);
    else this.editor.select(start, Math.max(end, word?.end ?? offset));
  }

  onUp() {
    clearTimeout(this.resting);
    this.from = null;
  }

  onClick(event) {
    if (this.closesMenu) return;
    if (this.isDragging) {
      this.isDragging = false;
      return;
    }
    const { editor } = this;
    const found = this.find(event);
    if (!found || event.target === editor.field) return;
    const { offset, word } = found;
    const { box } = editor;
    editor.isTyping = false;
    editor.goal = null;
    if (event.shiftKey) {
      this.selectWords(box?.start ?? editor.anchor, box?.end ?? editor.anchor, found);
      editor.box = null;
    } else if (event.detail >= 3) {
      this.selectLine(offset);
    } else if (word && (event.detail === 2 || !box || word.start !== box.start)) {
      editor.openBox(word);
    } else {
      editor.select(offset); // the box stays around the word in which the cursor is put
    }
    editor.focus();
    editor.isBusy = true;
    editor.onMoved();
    editor.marks.paintNow(); // not with the next frame: a letter typed before it would scroll to the old place of the field
  }

  selectLine(offset) {
    const text = this.editor.known;
    const end = text.indexOf("\n", offset);
    const start = text.slice(0, offset).lastIndexOf("\n") + 1;
    this.editor.box = null;
    this.editor.select(start, end < 0 ? text.length : end);
  }

  // The browser's own menu (Cut, Copy, Paste) only opens on a text field, so the field goes under the pointer.
  offerMenu(event) {
    const { editor } = this;
    const found = this.find(event);
    if (!found) return;
    const { start, end } = editor.selection;
    const isOnSelection = editor.isActive && start < end && found.offset >= start && found.offset <= end;
    if (!isOnSelection) {
      editor.box = null;
      editor.select(found.word?.start ?? found.offset, found.word?.end ?? found.offset);
    }
    editor.focus();
    editor.onMoved();
    editor.marks.paintNow();
    const area = this.writing.getBoundingClientRect();
    editor.field.classList.add("under-pointer");
    Object.assign(editor.field.style, {
      left: `${event.clientX - area.left - 10}px`, top: `${event.clientY - area.top - 10}px`,
    });
    setTimeout(() => {
      editor.field.classList.remove("under-pointer");
      editor.paint();
    }, 300);
  }
}
