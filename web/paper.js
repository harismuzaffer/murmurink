// The writing area: words in reading order, each drawn in ink or in the standard font.
//
// Every word sits on the shared baseline because its picture takes no height of its own: negative
// margins cancel it (see place()). A word is only touched when its own text or ink changes.
import { PASSAGE } from "./passages.js";

const INK_PATIENCE = 80; // ms to wait for a picture before showing the word in the standard font
const VARIANTS = 4; // the same number as in khatt/server/dictation.py
const SAVE_SCALE = 2;
const MAX_CANVAS_HEIGHT = 30000; // Firefox refuses canvases taller than 32767

class Word {
  constructor(text, seed = 0) {
    this.text = text;
    this.seed = seed;
    this.ink = null;
    this.settled = true;
    this.editing = false; // an input is in its place, which late ink must not push out
    this.shown = null; // what is on screen: a picture address, or the text itself
    this.element = document.createElement("span");
    this.element.className = "word";
  }

  update({ text = this.text, ink = this.ink, settled = this.settled }) {
    this.text = text;
    this.ink = ink;
    this.settled = settled;
    this.element.dataset.text = text;
    this.element.classList.toggle("newest", !settled);
    return this.draw();
  }

  async draw() {
    const { ink, text } = this;
    const wanted = ink ? ink.src : text;
    if (this.shown === wanted || this.editing) return;
    if (!ink) {
      this.showText();
      return;
    }
    // The old word stays until the new picture is decoded, so nothing blinks.
    const isCurrent = () => !this.editing && this.ink?.src === ink.src && this.shown !== ink.src;
    const late = setTimeout(() => isCurrent() && this.showText(), INK_PATIENCE);
    const picture = new Image();
    picture.src = ink.src;
    try {
      await picture.decode();
      if (isCurrent()) this.showInk(picture, ink);
    } catch {
      // The picture is gone, for example because the server stopped. The word must still be readable.
      if (isCurrent()) this.showText();
    } finally {
      clearTimeout(late);
    }
  }

  showText() {
    this.element.replaceChildren(this.text);
    this.shown = this.text;
  }

  showInk(picture, ink) {
    picture.alt = this.text;
    place(picture, ink);
    this.element.replaceChildren(picture);
    this.shown = ink.src;
  }
}

// The box in which a word is corrected.
function correctionInput(word) {
  const input = document.createElement("input");
  input.value = word.text;
  input.dir = "rtl";
  input.lang = "ar";
  input.style.width = `max(${word.element.offsetWidth}px, 5em)`;
  return input;
}

// Sizes the picture relative to the writing size, with its baseline on the line's baseline.
function place(picture, ink) {
  const size = (pixels) => `calc(var(--size) * ${pixels / ink.line_height})`;
  picture.style.width = size(ink.width);
  picture.style.height = size(ink.height);
  picture.style.marginTop = size(-ink.baseline);
  picture.style.marginBottom = size(ink.baseline - ink.height);
  picture.style.marginLeft = size(ink.advance - ink.width);
}

export class Paper {
  // drawInk(words) returns their ink, or null if another handwriting was chosen in the meantime.
  // onChange() is called after any change by hand.
  constructor(sheet, writing, { drawInk, onChange }) {
    this.sheet = sheet; // scrolls
    this.writing = writing; // holds the words
    this.drawInk = drawInk;
    this.onChange = onChange;
    this.words = [];
    this.following = true;
    this.editable = false;
    this.baselineMark = document.createElement("span");
    this.baselineMark.className = "baseline-mark";
    this.writing.prepend(this.baselineMark);
    sheet.addEventListener("scroll", () => (this.following = this.isAtEnd()));
    writing.addEventListener("click", (event) => this.edit(this.wordOf(event.target)));
    writing.addEventListener("keydown", (event) => this.onKey(event));
    new ResizeObserver(() => this.onResize()).observe(sheet);
    document.fonts.ready.then(() => this.alignRules());
  }

  // --- Live text

  // `recording` lists the words of the current recording. Replace it from index `from` on.
  update(recording, from, given) {
    given.forEach((content, i) => {
      let word = recording[from + i];
      if (!word) {
        word = new Word(content.text);
        recording.push(word);
        this.append(word);
      }
      word.update(content).then(() => this.follow());
    });
    recording.splice(from + given.length).forEach((word) => this.remove(word));
    this.follow();
  }

  append(word) {
    this.words.push(word);
    this.writing.append(word.element, " ");
  }

  remove(word) {
    this.words = this.words.filter((other) => other !== word);
    word.element.nextSibling?.remove(); // the space after it
    word.element.remove();
  }

  // While somebody speaks the page only grows, so that a word coming and going at the start of a
  // line does not make the view jump.
  setLive(live) {
    this.live = live;
    this.setEditable(!live);
    if (live) this.scrollToEnd();
    else this.writing.style.minHeight = "";
  }

  follow() {
    if (this.live) this.writing.style.minHeight = `${this.writing.scrollHeight}px`;
    if (this.live && this.following) this.scrollToEnd();
  }

  scrollToEnd() {
    this.sheet.scrollTop = this.sheet.scrollHeight;
    this.following = true;
  }

  isAtEnd() {
    return this.sheet.scrollHeight - this.sheet.clientHeight - this.sheet.scrollTop < this.pitch();
  }

  // --- Whole page

  get text() {
    return this.words.map((word) => word.text).join(" ");
  }

  get isEmpty() {
    return this.words.length === 0;
  }

  // Put back the text of an earlier visit, in the standard font until it is redrawn.
  restore(text) {
    for (const word of text.split(" ").filter(Boolean).map((one) => new Word(one))) {
      this.append(word);
      word.update({});
    }
    this.setEditable(true);
  }

  // Returns a function that puts everything back.
  clear() {
    const words = this.words;
    words.slice().forEach((word) => this.remove(word));
    return () => {
      const newer = this.words;
      newer.slice().forEach((word) => this.remove(word));
      [...words, ...newer].forEach((word) => this.append(word));
      this.setEditable(this.editable);
    };
  }

  // Draw every word again, after the handwriting was changed.
  async redraw() {
    this.number();
    const words = this.words.slice();
    const inks = await this.drawInk(words);
    if (inks) words.forEach((word, i) => word.update({ ink: inks[i] }));
  }

  // Repeated words get different seeds, so that they do not look like copies.
  number() {
    const seen = new Map();
    for (const word of this.words) {
      const count = seen.get(word.text) ?? 0;
      word.seed = count % VARIANTS;
      seen.set(word.text, count + 1);
    }
  }

  // --- Correcting a word

  setEditable(editable) {
    this.editable = editable;
    for (const { element } of this.words) {
      element.removeAttribute("role");
      element.removeAttribute("tabindex");
      if (editable) {
        element.setAttribute("role", "button");
        element.tabIndex = -1;
      }
    }
    // One stop for the Tab key; arrow keys move between words.
    if (editable && this.words.length) this.words[0].element.tabIndex = 0;
  }

  wordOf(target) {
    const element = target.closest(".word");
    return this.words.find((word) => word.element === element);
  }

  onKey(event) {
    const word = this.wordOf(event.target);
    if (!word || !this.editable || event.target.tagName === "INPUT") return;
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      this.edit(word);
      return;
    }
    // The text runs right to left, so the next word is on the left.
    const step = { ArrowLeft: 1, ArrowRight: -1 }[event.key];
    const next = step && this.words[this.words.indexOf(word) + step];
    if (next) {
      event.preventDefault();
      this.focus(next);
    }
  }

  focus(word) {
    this.words.forEach((other) => (other.element.tabIndex = -1));
    word.element.tabIndex = 0;
    word.element.focus();
  }

  edit(word) {
    if (!word || !this.editable || word.element.querySelector("input")) return;
    const before = [...word.element.childNodes];
    const input = correctionInput(word);
    word.editing = true;
    let open = true; // removing the input also makes it lose focus, which must not close it twice
    const close = (keep, refocus) => {
      if (!open) return;
      open = false;
      const texts = input.value.split(/\s+/).filter(Boolean);
      if (keep && texts.join(" ") !== word.text) this.correct(word, texts, refocus);
      else this.leaveUnchanged(word, before, refocus);
    };
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter") close(true, true);
      if (event.key === "Escape") close(false, true);
      if (event.key === "Enter" || event.key === "Escape") event.preventDefault();
    });
    input.addEventListener("blur", () => close(true, false));
    word.element.removeAttribute("role"); // a button must not contain an input
    word.element.replaceChildren(input);
    input.focus();
    input.select();
  }

  leaveUnchanged(word, before, refocus) {
    word.element.replaceChildren(...before);
    word.editing = false;
    word.draw(); // ink that arrived in the meantime
    word.element.setAttribute("role", "button");
    if (refocus) this.focus(word);
  }

  // Replace one word by none, one or several words, and draw the new ones.
  async correct(word, texts, refocus) {
    const index = this.words.indexOf(word);
    const corrected = texts.map((text) => new Word(text));
    for (const { element } of corrected) word.element.before(element, " ");
    this.remove(word);
    this.words.splice(index, 0, ...corrected);
    this.setEditable(true);
    const neighbour = this.words[Math.min(index, this.words.length - 1)];
    corrected.forEach((one) => one.update({})); // the text shows at once, in the standard font
    if (refocus && neighbour) this.focus(neighbour);
    this.onChange();
    if (!corrected.length) return;
    corrected.forEach((one) => {
      const same = this.words.slice(0, this.words.indexOf(one)).filter((other) => other.text === one.text);
      one.seed = same.length % VARIANTS;
    });
    const inks = await this.drawInk(corrected);
    if (inks) corrected.forEach((one, i) => one.update({ ink: inks[i] }));
  }

  // --- Layout

  pitch() {
    return parseFloat(getComputedStyle(this.writing).lineHeight);
  }

  // Distance from the top of the writing to the baseline of its first line.
  firstBaseline() {
    return this.baselineMark.getBoundingClientRect().bottom - this.writing.getBoundingClientRect().top;
  }

  onResize() {
    this.alignRules();
    if (this.live && this.following) this.scrollToEnd();
  }

  // The ruled lines are a background; move them so that the words stand on them.
  alignRules() {
    this.sheet.style.setProperty("--first-baseline", `${this.firstBaseline()}px`);
  }

  // --- Picture of the page

  // The same page as on the screen, down to the last line of writing.
  async toPicture() {
    const area = this.writing.getBoundingClientRect();
    const last = this.words.at(-1).element.getBoundingClientRect();
    const height = last.bottom - area.top + this.pitch() / 2;
    const scale = Math.min(SAVE_SCALE, MAX_CANVAS_HEIGHT / height);
    const page = layer(area.width, height, scale);
    const style = getComputedStyle(this.writing);
    this.drawPaper(page, style, area.width, height);
    page.drawImage(this.drawWords(style, area, height, scale), 0, 0, area.width, height);
    const { canvas } = page;
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
    if (!blob) throw new Error("The browser could not make the picture");
    return blob;
  }

  drawPaper(pen, style, width, height) {
    const value = (name) => style.getPropertyValue(name).trim();
    pen.fillStyle = value("--page");
    pen.fillRect(0, 0, width, height);
    if (this.sheet.dataset.paper !== "lined") return;
    pen.fillStyle = value("--rule");
    for (let y = this.firstBaseline() + 1; y < height; y += this.pitch()) pen.fillRect(0, y, width, 1);
    for (let y = this.firstBaseline() + 1 - this.pitch(); y > 0; y -= this.pitch()) pen.fillRect(0, y, width, 1);
    pen.fillStyle = value("--margin-line");
    pen.fillRect(width - parseFloat(value("--margin-at")) - 1, 0, 1, height);
  }

  // All words on a transparent layer, so that they can be given one colour together.
  drawWords(style, area, height, scale) {
    const pen = layer(area.width, height, scale);
    pen.font = `${style.fontSize} ${style.fontFamily}`;
    pen.fillStyle = style.color;
    pen.direction = "rtl";
    pen.textAlign = "right";
    for (const word of this.words) this.drawOn(pen, word, area);
    const colour = style.getPropertyValue("--one-ink").trim();
    if (colour) {
      pen.globalCompositeOperation = "source-in"; // only where there is ink
      pen.fillStyle = colour;
      pen.fillRect(0, 0, area.width, height);
    }
    return pen.canvas;
  }

  drawOn(pen, word, area) {
    const box = word.element.getBoundingClientRect();
    const picture = word.element.querySelector("img");
    if (picture) {
      const inked = picture.getBoundingClientRect();
      pen.drawImage(picture, inked.left - area.left, inked.top - area.top, inked.width, inked.height);
      return;
    }
    const line = Math.round((box.top - area.top - this.firstLineTop()) / this.pitch());
    pen.fillText(word.text, box.right - area.left, this.firstBaseline() + line * this.pitch());
  }

  firstLineTop() {
    return this.words[0].element.getBoundingClientRect().top - this.writing.getBoundingClientRect().top;
  }
}

// An empty canvas to draw on in page pixels.
function layer(width, height, scale) {
  const canvas = document.createElement("canvas");
  canvas.width = Math.ceil(width * scale);
  canvas.height = Math.ceil(height * scale);
  const pen = canvas.getContext("2d");
  pen.scale(scale, scale);
  return pen;
}

// A few words in ink, for the preview of a new handwriting.
export async function drawSample(container, drawInk) {
  const words = PASSAGE.split(/\s+/).slice(0, 14).map((text) => new Word(text));
  const inks = await drawInk(words);
  container.replaceChildren(...words.flatMap((word) => [word.element, " "]));
  await Promise.all(words.map((word, i) => word.update({ ink: inks[i] })));
}
