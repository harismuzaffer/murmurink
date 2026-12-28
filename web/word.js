// One word on the page, drawn in ink or in the standard font.
//
// Every word sits on the shared baseline because its picture takes no height of its own: negative
// margins cancel it (see place()). A word is only touched when its own text or ink changes.
import { PASSAGE } from "./passages.js";
import { withoutHarakat } from "./tokens.js";

const INK_PATIENCE = 80; // ms to wait for a picture before showing the word in the standard font
const LEFT_TO_RIGHT = /\p{Script=Latin}/u;
const RIGHT_TO_LEFT = /[\p{Script=Arabic}\p{Script=Hebrew}]/u;
const JOINED = /[\p{M}\u200c\u200d\udc00-\udfff]/u; // belongs to the letter before it

// A hidden place to measure words in the standard font.
const measuring = document.createElement("span");
measuring.className = "measuring";
measuring.setAttribute("aria-hidden", "true");
document.body.append(measuring);

export class Word {
  constructor(text, seed = 0) {
    this.text = text;
    this.seed = seed;
    this.ink = null;
    this.settled = true;
    this.drawnFor = null; // the handwriting its ink was asked for, see Paper.drawMissing()
    this.plain = null; // the text without the harakat that Khatt added
    this.shown = null; // what is on screen: a picture address, or the text itself
    this.element = document.createElement("span");
    this.element.className = text ? "word" : "gap"; // a gap is an extra space, or the place of a word to come
    this.element.dataset.text = text;
    this.space = document.createTextNode(" ");
    this.onPage = false; // only for dictated words: settled, so it belongs to the user from now on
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
    if (this.shown === wanted) return;
    if (!ink) {
      this.showText();
      return;
    }
    // The old word stays until the new picture is decoded, so nothing blinks.
    const isCurrent = () => this.ink?.src === ink.src && this.shown !== ink.src;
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
    this.element.classList.toggle("flowing", this.direction === "ltr");
    this.element.replaceChildren(this.text);
    this.shown = this.text;
  }

  showInk(picture, ink) {
    picture.alt = this.text;
    place(picture, ink);
    this.element.classList.remove("flowing");
    this.element.replaceChildren(picture);
    this.shown = ink.src;
  }

  // The typing place in an extra space, only while the cursor is there.
  holdOpen(isOpen) {
    this.element.textContent = isOpen ? "\u200b" : "";
  }

  // Harakat for a word that the user has not changed. Returns whether they fit.
  addHarakat(text) {
    if (withoutHarakat(text) !== withoutHarakat(this.text)) return false;
    this.plain ??= this.text;
    this.text = text;
    return true;
  }

  // --- Places inside the word

  get direction() {
    return directionOf([this]) ?? "rtl";
  }

  // The places where a cursor may stand: not between a letter and its marks.
  stops() {
    const stops = [];
    for (let i = 0; i <= this.text.length; i++) if (!JOINED.test(this.text[i] ?? "")) stops.push(i);
    return stops;
  }

  // The box of the cursor before letter `i`. A picture does not say where its letters are, so there it is
  // estimated from the letters' share of the word in the standard font.
  boxAt(i) {
    const box = this.element.getBoundingClientRect();
    const letters = this.element.firstChild;
    if (letters instanceof Text) return letterBox(letters, i);
    const share = i === 0 ? 0 : i >= this.text.length ? 1 : this.shareBefore(i);
    const x = this.direction === "rtl" ? box.right - share * box.width : box.left + share * box.width;
    return new DOMRect(x, box.top, 0, box.height);
  }

  shareBefore(i) {
    if (this.measured !== this.text) {
      measuring.textContent = this.text;
      const box = measuring.getBoundingClientRect();
      const letters = measuring.firstChild;
      const start = this.direction === "rtl" ? box.right : box.left;
      this.shares = Array.from({ length: this.text.length }, (_, place) =>
        Math.abs(letterBox(letters, place).left - start) / (box.width || 1));
      this.measured = this.text;
    }
    return this.shares[i];
  }
}

function letterBox(letters, i) {
  const range = document.createRange();
  range.setStart(letters, Math.min(i, letters.length));
  return range.getBoundingClientRect();
}

// The direction of a line: that of its first letter. Undefined if it has none.
export function directionOf(words) {
  for (const { text } of words) {
    for (const letter of text) {
      if (RIGHT_TO_LEFT.test(letter)) return "rtl";
      if (LEFT_TO_RIGHT.test(letter)) return "ltr";
    }
  }
}

// Sizes the picture relative to the writing size, with its baseline on the line's baseline.
function place(picture, ink) {
  const size = (pixels) => `calc(var(--size) * var(--larger, 1) * ${pixels / ink.line_height})`;
  picture.style.width = size(ink.width);
  picture.style.height = size(ink.height);
  picture.style.marginTop = size(-ink.baseline);
  picture.style.marginBottom = size(ink.baseline - ink.height);
  picture.style.marginLeft = size(ink.advance - ink.width);
}

// A few words in ink, for the preview of a new handwriting.
export async function drawSample(container, drawInk) {
  const words = PASSAGE.split(/\s+/).slice(0, 14).map((text) => new Word(text));
  const inks = await drawInk(words);
  container.replaceChildren(...words.flatMap((word) => [word.element, " "]));
  await Promise.all(words.map((word, i) => word.update({ ink: inks[i] })));
}
