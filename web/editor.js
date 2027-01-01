// Changing the text by hand: cursor, selection, typing, pasting, undo.
//
// The words on the page are pictures, so the browser cannot edit them itself. An invisible text field holds
// the same text and has the keyboard: the browser does there what it always does with typing, moving, copying
// and phone keyboards, and a screen reader finds ordinary text in it. Each change is found by comparing
// (onInput) and made in the tokens; the cursor and the selection are painted on the page.
// Words that are still being recognised are not in the text field, so nothing can change them.
import { History } from "./history.js";
import { Marks } from "./marks.js";
import { Pointer } from "./pointer.js";
import { Spots } from "./spots.js";
import { copiedText, isLine, placesOf, splice, tokenAt, valueOf, withoutHarakat } from "./tokens.js";
import { Word } from "./word.js";

const INK_AFTER = 1000; // ms without typing after which the word at the cursor is drawn in ink too
// Control characters, and direction marks that other programs add.
const INVISIBLE = /[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]/g;

export class Editor {
  constructor(paper, { onChange, onPlace, buttons }) {
    this.paper = paper;
    this.onChange = onChange;
    this.onPlace = onPlace;
    this.buttons = buttons; // Undo, New line, New paragraph and Title
    this.history = new History();
    this.isBusy = false; // the user is at work in the text, so the view must stay
    this.box = null; // {start, end, step}: the word being corrected, after a click on it
    this.isTyping = false; // the next letter belongs to the same step for undo
    this.isComposing = false; // a phone or input method is putting a word together
    this.waiting = []; // what has to wait for that
    this.leftFor = null; // what has the keyboard since the text field lost it
    this.goal = null; // the x that Up and Down try to keep
    this.known = ""; // the text field's text when last looked at

    this.field = document.createElement("textarea");
    Object.assign(this.field, { className: "typing", wrap: "off", dir: "auto", spellcheck: false, readOnly: true });
    this.field.setAttribute("autocomplete", "off");
    this.field.setAttribute("autocapitalize", "off");
    this.field.dataset.tLabel = "writing"; // its spoken label, see strings.js
    this.marks = new Marks(this);
    this.listen();
    this.pointer = new Pointer(this, paper.writing);
  }

  listen() {
    const { field } = this;
    field.addEventListener("beforeinput", (event) => this.onBeforeInput(event));
    field.addEventListener("input", () => this.onInput());
    field.addEventListener("keydown", (event) => this.onKey(event));
    field.addEventListener("paste", (event) => this.onPaste(event));
    field.addEventListener("copy", (event) => this.onCopy(event));
    field.addEventListener("cut", (event) => this.onCopy(event));
    field.addEventListener("focus", () => this.onFocus());
    field.addEventListener("blur", (event) => this.onBlur(event));
    this.buttons.addEventListener("focusout", () => setTimeout(() => this.isEditing || this.paper.refresh()));
    field.addEventListener("compositionstart", () => (this.isComposing = true));
    // Firefox sends the last input event after this one.
    field.addEventListener("compositionend", () => setTimeout(() => this.endComposing()));
    document.addEventListener("selectionchange", () => this.isActive && this.onMoved());
  }

  // After the text of the last visit is on the page.
  open() {
    this.field.readOnly = false;
    this.history = new History();
    this.select(this.known.length);
  }

  get isActive() {
    return document.activeElement === this.field;
  }

  // Whether the next letter belongs to the last step for undo.
  get isInStep() {
    return Boolean(this.box?.step) || this.isTyping;
  }

  // The cursor also counts as being in the text after the Tab key has moved from there to these buttons.
  get isEditing() {
    return this.isActive || (this.hasLeftForButtons && this.buttons.contains(document.activeElement));
  }

  get selection() {
    return { start: this.field.selectionStart, end: this.field.selectionEnd };
  }

  // The moving end of the selection.
  get head() {
    return this.field.selectionDirection === "backward" ? this.field.selectionStart : this.field.selectionEnd;
  }

  get anchor() {
    return this.field.selectionDirection === "backward" ? this.field.selectionEnd : this.field.selectionStart;
  }

  // Whether the user is writing at the end, where dictated words are added.
  get isAtEnd() {
    return this.isActive && this.field.selectionEnd === this.known.length;
  }

  select(anchor, head = anchor) {
    this.field.setSelectionRange(Math.min(anchor, head), Math.max(anchor, head), head < anchor ? "backward" : "forward");
  }

  focus() {
    if (!this.isActive) this.marks.placeCursor();
    this.field.focus({ preventScroll: true });
  }

  // No cursor and no phone keyboard until the user goes into the text again.
  leave() {
    if (this.isActive) this.field.blur();
  }

  // --- Changes

  onBeforeInput(event) {
    if (event.inputType === "historyUndo" || event.inputType === "historyRedo") {
      event.preventDefault(); // the browser's own list of changes does not know about dictated words
      if (event.inputType === "historyUndo") this.undo();
      else this.redo();
    } else if (event.inputType === "insertLineBreak" && !this.isComposing) {
      event.preventDefault();
      if (this.box) this.finishBox(); // a phone keyboard, which sends no Enter key
      else this.breakLine();
    }
  }

  // The browser has changed the field: find out what, and do the same on the page.
  onInput() {
    const { value } = this.field;
    const old = this.known;
    if (value === old) return;
    let behind = value.length - this.field.selectionEnd; // what follows the cursor is unchanged
    if (!old.endsWith(value.slice(value.length - behind))) behind = sameEnd(old, value);
    behind = Math.min(behind, old.length);
    const end = old.length - behind;
    const until = value.length - behind;
    let start = 0;
    while (start < Math.min(end, until) && old[start] === value[start]) start++;
    this.known = value;
    this.edit(start, end, value.slice(start, until).replace(/[^\S\n]/g, " "));
  }

  onPaste(event) {
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain");
    if (text) this.replaceSelection(text.replace(/\r\n?/g, "\n").replace(INVISIBLE, "").replace(/[^\S\n]/g, " "));
  }

  onCopy(event) {
    const { start, end } = this.selection;
    event.preventDefault();
    if (start === end) return;
    event.clipboardData.setData("text/plain", copiedText(this.paper.tokens, start, end));
    if (event.type === "cut") this.replaceSelection("");
  }

  replaceSelection(text) {
    if (this.field.readOnly) return;
    const { start, end } = this.selection;
    this.isTyping = false;
    this.edit(start, end, text);
    this.isTyping = false;
  }

  // A new line, without leaving the space between two words at its start or at the end of the old one.
  breakLine(count = 1) {
    const { start, end } = this.selection;
    const before = this.known[start - 1] === " " ? 1 : 0;
    const after = this.known[end] === " " ? 1 : 0;
    this.select(start - before, end + after);
    this.replaceSelection("\n".repeat(count));
  }

  edit(start, end, text) {
    const before = this.paper.tokens;
    const { tokens, caret } = splice(before, start, end, text, newWord);
    const { box } = this;
    const isInBox = Boolean(box && start >= box.start && end <= box.end && !text.includes("\n"));
    const isLetter = !/\s/.test(text) && (text.length === 1 || (!text && end - start === 1));
    const joins = isInBox ? Boolean(box.step) : this.isTyping && isLetter && end - start + text.length === 1;
    this.history.add(before, tokens, joins);
    this.isTyping = isLetter;
    this.box = isInBox ? { start: box.start, end: box.end + text.length - (end - start), step: this.history.last } : null;
    this.show(tokens, caret);
  }

  // Any other change to the text: one step for undo. Returns the step.
  change(tokens, anchor = null, head = anchor) {
    this.isTyping = false;
    this.box = null;
    this.history.add(this.paper.tokens, tokens, false);
    this.show(tokens, anchor ?? valueOf(tokens).length, head ?? undefined);
    return this.history.last;
  }

  show(tokens, anchor, head = anchor) {
    this.paper.setTokens(tokens);
    if (!this.isComposing) this.select(anchor, head);
    this.isBusy = this.isActive;
    this.marks.mustShowCursor = this.isActive;
    this.paint();
    this.inkLater();
    this.onChange();
    this.onPlace();
  }

  undo() {
    this.finishComposing();
    this.travel(this.history.undo(this.paper.tokens));
  }

  redo() {
    this.finishComposing();
    this.travel(this.history.redo(this.paper.tokens));
  }

  travel(tokens) {
    if (!tokens) return;
    const old = valueOf(this.paper.tokens);
    const value = valueOf(tokens);
    const { anchor, head } = this;
    this.box = null;
    this.isTyping = false;
    if (value === old) {
      this.show(tokens, anchor, head);
    } else {
      // The cursor goes to where the change was.
      let start = 0;
      while (start < Math.min(old.length, value.length) && old[start] === value[start]) start++;
      const behind = Math.min(sameEnd(old, value), value.length - start, old.length - start);
      this.show(tokens, value.length - behind);
    }
    this.paper.drawMissing(); // the handwriting may have been changed since
  }

  // --- Changes that do not come from the user

  // Make the field's text the same as the page's. The cursor stays where it is, because dictated words
  // are only added behind it. While a word is being put together the field must not be touched.
  sync() {
    if (this.isComposing) return;
    const value = valueOf(this.paper.tokens);
    const { field } = this;
    if (field.value !== value) {
      const { anchor, head } = this;
      if (value.startsWith(field.value)) {
        field.setRangeText(value.slice(field.value.length), field.value.length, field.value.length, "preserve");
      } else {
        field.value = value;
      }
      this.select(Math.min(anchor, value.length), Math.min(head, value.length));
    }
    this.known = value;
    this.paint();
  }

  // For changes that Murmurink makes in words or of words: the cursor and selection stay at the same letters.
  keepPlace(change) {
    if (this.isComposing) {
      this.waiting.push(() => this.keepPlace(change));
      return;
    }
    const { tokens } = this.paper;
    const places = placesOf(tokens);
    const kept = [this.anchor, this.head, this.box?.start ?? 0, this.box?.end ?? 0].map((offset) => {
      const index = tokenAt(tokens, places, offset);
      const inside = offset - places.starts[index];
      const { text = "" } = tokens[index];
      return { token: tokens[index], index, letters: withoutHarakat(text.slice(0, inside)).length, isEnd: inside === text.length };
    });
    change();
    const now = this.paper.tokens;
    const { starts, ends } = placesOf(now);
    const [anchor, head, start, end] = kept.map(({ token, index, letters, isEnd }) => {
      const at = now.indexOf(token);
      if (at >= 0) return isEnd ? ends[at] : starts[at] + lengthWithMarks(token.text ?? "", letters);
      return isEnd ? endOfNew(tokens, index, now, ends) : startOfNew(tokens, index, now, starts, ends);
    });
    this.select(anchor, head);
    if (this.box) Object.assign(this.box, { start, end });
    this.paint();
  }

  // Before a button acts: phone keyboards keep a word open for a long time. Leaving the field closes it.
  finishComposing() {
    if (!this.isComposing) return;
    this.field.blur();
    this.field.focus({ preventScroll: true });
    this.endComposing();
  }

  endComposing() {
    this.onInput();
    this.isComposing = false;
    this.sync();
    this.waiting.splice(0).forEach((change) => change());
  }

  // --- Cursor and selection

  onKey(event) {
    if (event.isComposing) return;
    this.isBusy = true;
    if (/^(Arrow|Home|End|Page)/.test(event.key)) {
      this.isTyping = false;
      this.marks.mustShowCursor = true;
    }
    const shortcut = (event.ctrlKey || event.metaKey) && !event.altKey && latinKey(event);
    if (shortcut === "z" || shortcut === "y") {
      event.preventDefault();
      if (shortcut === "y" || event.shiftKey) this.redo();
      else this.undo();
      return;
    }
    if (event.key === "Enter" && this.box) {
      event.preventDefault(); // the word is finished; the next Enter makes a new line
      this.finishBox();
    } else if (event.key === "Escape") {
      event.preventDefault();
      if (this.box) this.cancelBox();
      else this.isBusy = false;
    } else if ((event.key === "Backspace" || event.key === "Delete") && this.isBoxSelected()) {
      event.preventDefault();
      this.removeBoxed();
    } else if (!event.ctrlKey && !event.metaKey && !event.altKey) {
      this.moveByKey(event);
    }
  }

  moveByKey(event) {
    const { key } = event;
    if (key !== "ArrowUp" && key !== "ArrowDown" && !key.startsWith("Page")) this.goal = null;
    const spots = new Spots(this.paper);
    const page = Math.max(1, Math.floor(this.paper.sheet.clientHeight / spots.pitch) - 1);
    const step = { ArrowUp: -1, ArrowDown: 1, PageUp: -page, PageDown: page }[key];
    let head;
    if (step) {
      this.goal ??= spots.cursorAt(this.head).x;
      head = spots.vertical(this.head, step, this.goal);
    } else if (key === "Home" || key === "End") {
      head = spots.rowEnd(this.head, key === "Home");
    } else {
      return; // the browser moves to the left and right, also in mixed text
    }
    event.preventDefault();
    this.select(event.shiftKey ? this.anchor : head, head);
    this.onMoved();
  }

  // A click on a word puts it in a box: typing replaces it, Enter finishes, Escape takes everything back.
  openBox({ start, end }) {
    this.box = { start, end, step: null };
    this.select(start, end);
  }

  isBoxSelected() {
    const { start, end } = this.selection;
    return Boolean(this.box) && start < end && start === this.box.start && end === this.box.end;
  }

  finishBox() {
    const { end } = this.box;
    this.box = null;
    this.isTyping = false;
    this.select(end);
    this.isBusy = false; // the view may follow the voice again
    this.onMoved();
  }

  cancelBox() {
    const { start, step } = this.box;
    if (step && this.history.last === step) this.undo();
    else this.select(start);
    this.box = null;
    this.isBusy = false;
    this.onMoved();
  }

  // Remove a whole word and one of the spaces around it.
  removeBoxed() {
    const { start, end } = this.box;
    this.box = null;
    if (this.known[end] === " ") this.select(start, end + 1);
    else if (this.known[start - 1] === " ") this.select(start - 1, end);
    this.replaceSelection("");
  }

  onMoved() {
    const { start, end } = this.selection;
    if (this.box && (start < this.box.start || end > this.box.end)) this.box = null;
    if (this.isTyping === false) this.inkLater();
    this.paint();
    this.onPlace();
  }

  onFocus() {
    this.isBusy = true;
    this.leftFor = null;
    this.hasLeftForButtons = false;
    this.paper.render(); // without the mark for the next word
    this.paint();
    this.onPlace();
  }

  onBlur({ relatedTarget }) {
    this.leftFor = relatedTarget;
    this.hasLeftForButtons = this.buttons.contains(relatedTarget);
    this.paper.render();
    this.box = null;
    this.isTyping = false;
    this.isBusy = false;
    this.paper.drawMissing();
    this.paint();
    this.onPlace();
  }

  // Finished words get their ink at once, the one being typed after a moment.
  inkLater() {
    clearTimeout(this.inking);
    this.paper.drawMissing(this.isActive ? this.wordAtCursor() : null);
    this.inking = setTimeout(() => this.paper.drawMissing(), INK_AFTER);
  }

  wordAtCursor() {
    const { tokens } = this.paper;
    return tokens[tokenAt(tokens, placesOf(tokens), this.head)];
  }

  paint() {
    this.marks.paint();
  }

  // After the sheet has become smaller, for example for the keyboard of a phone.
  showCursor() {
    this.marks.mustShowCursor = true;
    this.paint();
  }
}

function newWord(text) {
  const word = new Word(text);
  if (text) word.update({}); // shows at once, in the standard font
  return word;
}

// Where words that took the place of the token at `index` end, or start: next to the tokens that are still there.
function endOfNew(old, index, now, ends) {
  const next = old.slice(index + 1).find((token) => now.includes(token));
  return ends[(next ? now.indexOf(next) : now.length) - 1];
}

function startOfNew(old, index, now, starts, ends) {
  const before = now.indexOf(old.slice(0, index).findLast((token) => now.includes(token)));
  const isWord = before + 1 < now.length && !isLine(now[before + 1]);
  return isWord ? starts[before + 1] : ends[before];
}

// How many characters at the end are the same.
function sameEnd(one, other) {
  let count = 0;
  while (count < Math.min(one.length, other.length) && one.at(-1 - count) === other.at(-1 - count)) count++;
  return count;
}

// The length of the first `letters` letters of a word, with the harakat between them.
function lengthWithMarks(text, letters) {
  let length = 0;
  while (length < text.length && withoutHarakat(text.slice(0, length + 1)).length <= letters) length++;
  return length;
}

// The Latin letter on a key, also while the keyboard is set to Arabic.
function latinKey({ key, code }) {
  return /^[a-z]$/i.test(key) ? key.toLowerCase() : code.replace("Key", "").toLowerCase();
}
