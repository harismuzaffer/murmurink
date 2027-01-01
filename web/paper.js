// The writing area: lines of words, some already settled and some still being recognised.
//
// `tokens` (see tokens.js) is the text that belongs to the user, who may change it at any time (editor.js).
// Dictated words are only ever added at its end. Those that may still change are shown after it and are locked.
import { matchingCounts } from "./breaks.js";
import { Editor } from "./editor.js";
import { directionOf, Word } from "./word.js";
import { fromPlainText, isLine, Line, toPlainText, withoutHarakat } from "./tokens.js";
import { Turns } from "./turns.js";

const VARIANTS = 4; // the same number as in murmurink/server/dictation.py
const FIRST_WORDS = 25; // the ink of so many words is asked for first, so that they come soon
const MOST_WORDS = 100; // and then of so many together
const MARKS = { ltr: "\u200e", rtl: "\u200f" };
const URDU = /[ٹڈڑںےہھۓ]/;

export class Paper {
  // drawInk(words) returns their ink, or null if another handwriting was chosen in the meantime.
  // `options` go to the editor: onChange() is called after any change by hand, onPlace() when the cursor moves
  // to another place, `buttons` holds the buttons for writing.
  constructor(sheet, writing, { drawInk, ...options }) {
    this.sheet = sheet; // scrolls
    this.writing = writing;
    this.drawInk = drawInk;
    this.tokens = [new Line()];
    this.recording = []; // the words of the current recording, by their number on the server
    this.breaks = []; // {count, line}: lines started behind `count` words of the recording, see breaks.js
    this.turns = new Turns(this); // lines that start where the speech changes its direction
    this.pendingMark = { text: "", element: document.createElement("span"), before: document.createTextNode(""), space: document.createTextNode("") };
    this.pendingMark.element.className = "pending";
    this.blankDirection = "rtl"; // of a line without letters
    this.handwriting = 0; // counts up when the handwriting changes, and all ink with it
    this.following = true;
    this.lines = document.createElement("div");
    this.lines.className = "lines";
    this.lines.setAttribute("aria-hidden", "true"); // the editor's text field is what a screen reader reads
    this.baselineMark = document.createElement("span");
    this.baselineMark.className = "baseline-mark";
    const firstLine = document.createElement("div");
    firstLine.className = "first-line";
    firstLine.append(this.baselineMark);
    writing.append(firstLine, this.lines);
    this.editor = new Editor(this, options);
    this.render();
    sheet.addEventListener("scroll", () => this.onScroll());
    for (const kind of ["wheel", "touchmove"]) {
      sheet.addEventListener(kind, () => (this.isScrolledByHand = true), { passive: true });
    }
    new ResizeObserver(() => this.onResize()).observe(sheet);
    document.fonts.ready.then(() => this.alignRules());
    document.fonts.addEventListener("loadingdone", () => this.alignRules()); // a style that arrived late
  }

  // --- Live text

  // Returns the list of its words, by their number on the server. `language` is the one that the user has chosen; the
  // server may name another one for some words.
  startRecording(language) {
    this.recording = Object.assign([], { language });
    this.breaks = [];
    this.turns = new Turns(this);
    this.setLive(true);
    return this.recording;
  }

  // Replace a recording from word `from` on. An earlier recording can still get its late ink.
  update(recording, from, given) {
    const before = recording.map((word) => word.text);
    const changed = given.map((content, i) => this.hear(recording, from + i, content));
    if (recording === this.recording) {
      recording.splice(from + given.length);
      this.moveBreaks(before);
      this.turns.update();
      this.settle();
      this.refresh();
    }
    changed.forEach((drawn) => drawn.then(() => this.onDrawn()));
  }

  hear(recording, index, { text, ink, settled, language = recording.language }) {
    const word = (recording[index] ??= new Word(text));
    Object.assign(word, { drawnFor: this.handwriting, drawnIn: language });
    if (word.onPage) {
      // Its text is final. An answer without the harakat that came since would take them away again.
      return word.text === text && ink ? word.update({ ink }) : Promise.resolve();
    }
    word.language = language;
    return word.update({ text, ink, settled });
  }

  // The words before a break may have been joined, split or corrected.
  moveBreaks(before) {
    if (!this.breaks.length) return;
    const settled = this.recording.findIndex((word) => !word.onPage);
    const first = settled < 0 ? this.recording.length : settled;
    const counts = matchingCounts(before.slice(first), this.recording.slice(first).map((word) => word.text));
    for (const one of this.breaks) one.count = first + counts[one.count - first];
  }

  // Settled words, and the breaks behind them, become part of the user's text.
  settle() {
    const tokens = this.tokens.slice(); // the history keeps the old list
    for (let i = 0; i <= this.recording.length; i++) {
      const last = tokens.at(-1);
      while (this.breaks[0]?.count <= i) tokens.push(this.breaks.shift().line);
      const word = this.recording[i];
      if (!word?.settled) break;
      if (word.onPage) continue;
      tokens.push(...this.turns.settle(word));
      // A cursor on the empty last line needs a place of its own, or typing would run into the new word.
      if (isLine(last) && last === tokens.at(-1) && this.editor.isAtEnd) tokens.push(new Word(""));
      tokens.push(word);
      word.onPage = true;
    }
    this.tokens = tokens;
  }

  // Start lines behind everything that is shown now, also behind words that may still change.
  addLines(count) {
    const lines = Array.from({ length: count }, () => new Line());
    this.placeLines(lines, null);
    let anchor;
    this.editor.history.addAct(
      (tokens) => {
        anchor = this.shown[this.shown.indexOf(lines[0]) - 1];
        this.breaks = this.breaks.filter(({ line }) => !lines.includes(line));
        return tokens.filter((token) => !lines.includes(token));
      },
      (tokens) => {
        const place = tokens.indexOf(anchor) + 1;
        if (place) return [...tokens.slice(0, place), ...lines, ...tokens.slice(place)];
        this.placeLines(lines, anchor);
        return this.tokens;
      },
    );
    this.refresh();
    this.scrollToEnd();
  }

  // Behind a dictated word that may still change, or behind the last one.
  placeLines(lines, word) {
    const count = this.recording.indexOf(word) + 1 || this.recording.length;
    this.breaks.push(...lines.map((line) => ({ count, line })));
    this.breaks.sort((one, other) => one.count - other.count);
    this.settle();
  }

  // When a recording ends, all that is on the page stays.
  endRecording() {
    this.recording.forEach((word) => word.update({ settled: true }));
    this.settle();
    this.setLive(false);
    this.refresh();
  }

  // A word from the server that is not on the page yet. `isInkCurrent` is false if its ink is out of date.
  makeWord({ text, ink }, isInkCurrent) {
    const word = new Word(text);
    word.ink = isInkCurrent ? ink : null;
    word.drawnFor = isInkCurrent ? this.handwriting : null;
    return word;
  }

  // Harakat for settled words: a list of {word, text, ink}. `ink` may be out of date after a dictation.
  addHarakat(given, isInkCurrent) {
    this.editor.keepPlace(() => {
      for (const { word, text, ink } of given) {
        if (!word?.addHarakat(text)) continue;
        if (isInkCurrent) word.update({ ink }).then(() => this.onDrawn());
        else this.renew(word);
      }
      this.refresh();
    });
    if (!isInkCurrent) this.drawMissing();
  }

  // While somebody speaks the page only grows, so that a word coming and going at the start of a
  // line does not make the view jump.
  setLive(live) {
    this.live = live;
    if (live) this.scrollToEnd();
    else this.writing.style.minHeight = "";
  }

  onDrawn() {
    this.follow();
    this.editor.paint();
  }

  // The view follows the voice, unless the user is changing something or has scrolled away.
  follow() {
    if (this.live) this.writing.style.minHeight = `${this.writing.scrollHeight}px`;
    if (this.live && this.following && !this.editor.isBusy) this.scrollToEnd();
  }

  onScroll() {
    this.following = this.isAtEnd();
    // Going to the end by hand means: show me what I say, although the cursor is still in the text.
    if (this.following && this.isScrolledByHand) this.editor.isBusy = false;
    this.isScrolledByHand = false;
  }

  scrollToEnd() {
    this.sheet.scrollTop = this.sheet.scrollHeight;
    this.following = true;
  }

  isAtEnd() {
    return this.sheet.scrollHeight - this.sheet.clientHeight - this.sheet.scrollTop < this.pitch();
  }

  // --- Showing the text

  setTokens(tokens) {
    this.tokens = tokens;
    this.refresh();
  }

  refresh() {
    this.render();
    this.editor.sync();
    this.follow();
  }

  render() {
    const shown = this.tokens.slice();
    for (let i = 0; i <= this.recording.length; i++) {
      for (const { count, line } of this.breaks) if (count === i) shown.push(line);
      const word = this.recording[i];
      if (word && !word.onPage) shown.push(...this.turns.before(word), word);
    }
    this.shown = shown.slice();
    if (this.showsNextPlace()) shown.push(this.pendingMark);
    const lines = [];
    for (const token of shown) {
      if (isLine(token)) lines.push({ line: token, words: [] });
      else lines.at(-1).words.push(token);
    }
    putInOrder(this.lines, lines.map(({ line }) => line.element));
    lines.forEach(({ line, words }) => showLine(line, words, this.blankDirection));
    // The margin of a ruled page is on the side where its first line starts.
    const { dir } = lines[0].line.element;
    if (this.sheet.dataset.starts !== dir) this.sheet.dataset.starts = dir;
  }

  // An empty last line shows where the next word will go, unless the cursor is in the text.
  showsNextPlace() {
    const last = this.shown.at(-1);
    return isLine(last) && (last.title || this.shown.length > 1) && !this.editor.isEditing;
  }

  get lastLine() {
    return this.shown.findLast(isLine);
  }

  get words() {
    return this.shown.filter((token) => token.text);
  }

  wordsByLine() {
    const lines = [];
    for (const token of this.shown) {
      if (isLine(token)) lines.push([]);
      else if (token.text) lines.at(-1).push(token);
    }
    return lines;
  }

  get text() {
    return toPlainText(this.shown);
  }

  get isEmpty() {
    return !this.shown.some((token) => token.text);
  }

  // --- Whole page

  // Put back the text of an earlier visit, in a ready-made style until it is redrawn.
  restore(text) {
    const tokens = fromPlainText(text, (one) => new Word(one));
    tokens.forEach((token) => isLine(token) || token.update({}));
    this.setTokens(tokens);
    this.editor.open();
  }

  // Returns a function that puts everything back.
  clear() {
    const old = this.tokens;
    const step = this.editor.change([new Line()]);
    return () => {
      if (this.editor.history.last === step) this.editor.undo();
      else this.editor.change([...old, ...this.tokens]); // what was written since stays, below
      this.drawMissing();
    };
  }

  // Draw every word again, after the handwriting was changed. Also reads the handwriting when there is
  // nothing to draw yet.
  redraw() {
    this.handwriting += 1;
    return this.drawMissing();
  }

  // Ask for the ink of all words that have none in this handwriting, except one that is being typed.
  async drawMissing(typed = null) {
    const { handwriting } = this;
    const languages = this.languagesOfWords();
    // A line becomes Urdu, or Arabic again, by its words. All of them then need the other handwriting.
    const isInOther = (word) => (word.drawnIn === "ur") !== (languages.get(word) === "ur");
    const missing = this.numbered().filter((word) => word !== typed && (word.drawnFor !== handwriting || isInOther(word)));
    if (!missing.length && this.hasRead === handwriting) return;
    this.hasRead = handwriting;
    missing.forEach((word) => Object.assign(word, { drawnFor: handwriting, drawnIn: languages.get(word) }));
    const wanted = this.inViewFirst(missing).map((word) => ({ word, text: word.text, seed: word.seed, language: languages.get(word) }));
    // At least one request: without words it only gets the handwriting ready.
    for (let i = 0, count = FIRST_WORDS; i === 0 || i < wanted.length; i += count, count = MOST_WORDS) {
      const part = wanted.slice(i, i + count);
      const inks = await this.drawInk(part);
      if (!inks || handwriting !== this.handwriting) return;
      part.forEach(({ word, text }, k) => {
        if (word.text === text) word.update({ ink: inks[k] }).then(() => this.onDrawn());
      });
    }
  }

  // The language of each word, whose handwriting it gets. A number or a mark belongs to its line.
  languagesOfWords() {
    const languages = new Map();
    for (const words of this.wordsByLine()) {
      const line = directionOf(words) ?? this.blankDirection;
      const rightToLeft = isUrdu(words) ? "ur" : "ar";
      for (const word of words) languages.set(word, (directionOf([word]) ?? line) === "ltr" ? "en" : rightToLeft);
    }
    return languages;
  }

  // Repeated words get different seeds, so that they do not look like copies.
  numbered() {
    const { words } = this;
    const seen = new Map();
    for (const word of words) {
      const count = seen.get(word.text) ?? 0;
      if (word.drawnFor !== this.handwriting) word.seed = count % VARIANTS;
      seen.set(word.text, count + 1);
    }
    return words;
  }

  // Give words another text with the same letters: `texts` belong to `words`, one by one. The text is the new one
  // at once; the old ink stays until the new one is there.
  rewrite(words, texts, change) {
    this.editor.keepPlace(() => {
      words.forEach((word, i) => {
        if (texts[i] !== word.text && change(word, texts[i])) this.renew(word);
      });
      this.refresh();
      this.drawMissing();
    });
  }

  // The word needs ink for its new text.
  renew(word) {
    word.drawnFor = null;
    word.update({});
  }

  // Things that belong to a word each, those with a word on the screen before the others.
  inViewFirst(things, wordOf = (word) => word) {
    const view = this.sheet.getBoundingClientRect();
    const isInView = (thing) => {
      const { top, bottom } = wordOf(thing).element.getBoundingClientRect();
      return bottom > view.top && top < view.bottom;
    };
    const { true: seen = [], false: others = [] } = Object.groupBy(things, isInView);
    return [...seen, ...others];
  }

  // --- Layout

  pitch() {
    return parseFloat(getComputedStyle(this.writing).lineHeight);
  }

  // Distance from the top of the writing to the baseline of its first line.
  firstBaseline() {
    return this.baselineMark.getBoundingClientRect().bottom - this.writing.getBoundingClientRect().top;
  }

  // For lines that have no letters yet.
  setBlankDirection(direction) {
    if (direction === this.blankDirection) return;
    this.blankDirection = direction;
    this.render();
    this.editor.paint();
  }

  onResize() {
    this.alignRules();
    if (this.editor.isBusy) this.editor.showCursor();
    if (this.live && this.following && !this.editor.isBusy) this.scrollToEnd();
  }

  // The ruled lines are a background; move them so that the words stand on them.
  alignRules() {
    this.sheet.style.setProperty("--first-baseline", `${this.firstBaseline()}px`);
    this.editor.paint();
  }
}

// Take away the harakat that Murmurink added; without a note of them (after a reload) all of them.
export const plainText = (word) => word.plain ?? withoutHarakat(word.text);

// Whether a line is Urdu. It is written as a whole in the Urdu handwriting or style, because one for Arabic has only some
// of the letters. A single Urdu letter in a long line is more likely a slip in an Arabic text.
export function isUrdu(words) {
  const start = words.slice(0, 40);
  return start.filter((word) => word.language === "ur" || URDU.test(word.text)).length * 8 > start.length;
}

function showLine(line, words, blankDirection) {
  const { element } = line;
  const direction = directionOf(words) ?? blankDirection;
  element.className = line.title ? "line title" : "line";
  if (element.dir !== direction) element.dir = direction;
  element.lang = direction === "ltr" ? "en" : isUrdu(words) ? "ur" : "ar";
  putInReadingOrder(words, direction);
  putInOrder(element, words.length ? words.flatMap((word) => [word.before, word.element, word.space]) : [line.mark]);
}

// An Arabic word is a box of its own, in which the browser sees no letters, and so is every word in ink. In a line of
// the other direction such words need invisible marks, or several of them would stand in the wrong order. A number
// belongs to the words before it. English words use the marks only while they are in ink, see Word.putMarks().
function putInReadingOrder(words, lineDirection) {
  let before = lineDirection;
  for (const word of words) {
    if (!word.text) continue;
    const own = directionOf([word]);
    const wanted = own ?? (/\p{N}/u.test(word.text) ? before : lineDirection);
    word.setMarks(wanted === lineDirection ? "" : MARKS[wanted]);
    before = own ?? before;
  }
}

// Makes these the children of `parent`, and only touches those that are new, gone or moved.
function putInOrder(parent, nodes) {
  const wanted = new Set(nodes);
  for (const child of [...parent.childNodes]) if (!wanted.has(child)) child.remove();
  let place = parent.firstChild;
  for (const node of nodes) {
    if (node === place) place = place.nextSibling;
    else parent.insertBefore(node, place);
  }
}
