// Corrections of what was heard: known phrases, the user's own words and slips of the tongue.
//
// The server sends them after the words (see "Fixes" in docs/ARCHITECTURE.md). A sure one is made at once, an
// unsure one is only marked, and both can be taken back. A corrected word is a new Word, like one that the user
// has typed. So a word that is still the same object has not been touched by anybody, and only those are changed.
import { plainText } from "./paper.js";
import { placesOf } from "./tokens.js";

// The states of a fix.
const SUGGESTED = "suggested";
const ARRIVING = "arriving"; // its pictures are being read
const MADE = "made";
const REFUSED = "refused"; // taken back, declined or too late: it never comes again

const PATIENCE = 500; // ms

export class Fixes {
  // onChange() after the text has changed, onMade(fix) after Murmurink has changed it by itself.
  // onBare(words) names words for which the server will send no harakat, because it takes the fix as made or not made.
  constructor(paper, { onChange, onMade, onBare }) {
    Object.assign(this, { paper, onChange, onMade, onBare });
    this.all = []; // {heard, now, heardText, text, isSure, isAccepted, state}: `heard` and `now` are lists of Words
    this.refused = new Set(); // the same mistake is not made twice in one visit
    this.marked = new Map(); // element: its classes
  }

  // A `fix` message.
  take(recording, { from, to, text, sure, words }, isInkCurrent) {
    const heard = recording.slice(from, to);
    const isKnown = this.all.some((other) => other.heard.some((word) => heard.includes(word)));
    if (!heard.length || heard.length !== to - from || isKnown) return;
    const { language } = heard[0];
    const now = words.map((word) => Object.assign(this.paper.makeWord(word, isInkCurrent), { language }));
    const fix = { heard, now, heardText: textOf(heard), text, isSure: sure, state: SUGGESTED };
    this.all.push(fix); // also if it cannot be made, because harakat may come for its words
    if (this.refused.has(keyOf(fix)) || placeOf(this.paper.tokens, heard) < 0) this.giveUp(fix);
    else if (sure) this.make(fix, false);
    else this.refresh();
  }

  // Put the new words in the place of the old ones. `isAsked` if the user has accepted it.
  async make(fix, isAsked = true) {
    fix.state = ARRIVING;
    fix.isAccepted = isAsked;
    // So that the page changes from ink to ink; but a correction must not wait long for a slow picture.
    await Promise.race([Promise.all(fix.now.map((word) => word.draw())), new Promise((go) => setTimeout(go, PATIENCE))]);
    this.paper.editor.keepPlace(() => {
      const { tokens } = this.paper;
      const at = placeOf(tokens, fix.heard);
      if (at < 0) {
        this.giveUp(fix); // the user was faster
      } else if (!isAsked && this.isInUse(fix.heard)) {
        fix.state = SUGGESTED; // nothing changes under the user's fingers
        this.onBare(fix.heard);
        this.refresh();
      } else {
        fix.before = tokens[at - 1];
        fix.after = tokens[at + fix.heard.length];
        this.change(fix, MADE, isAsked);
      }
    });
  }

  giveUp(fix) {
    fix.state = REFUSED;
    if (fix.isSure) this.onBare(fix.heard);
    this.refresh();
  }

  // The user wants the words as they were heard.
  refuse(fix) {
    this.refused.add(keyOf(fix));
    if (fix.state === MADE) this.paper.editor.keepPlace(() => this.change(fix, REFUSED, true));
    else fix.state = REFUSED;
    this.refresh();
  }

  // Make the fix or take it back, as a step that can be undone.
  change(fix, state, isAsked) {
    const { paper } = this;
    const { history } = paper.editor;
    const other = state === MADE ? REFUSED : MADE;
    const turn = (wanted) => (tokens) => {
      const changed = wanted === MADE ? swap(tokens, fix.heard, fix.now) : this.putBack(tokens, fix);
      if (!changed) return tokens;
      fix.state = wanted;
      return changed;
    };
    const tokens = turn(state)(paper.tokens);
    if (fix.state !== state) return;
    if (isAsked) {
      history.addAct(turn(other), turn(state));
      paper.editor.isTyping = false;
      paper.editor.box = null;
    } else {
      history.addBelow({ undo: turn(other), redo: turn(state) }, (list) => swap(list, fix.heard, fix.now), paper.editor.isInStep);
    }
    paper.setTokens(tokens);
    paper.drawMissing();
    if (isAsked) this.onBare(state === MADE ? fix.now : fix.heard);
    else this.onMade(fix);
    this.onChange();
  }

  putBack(tokens, fix) {
    if (fix.now.length) return swap(tokens, fix.now, fix.heard);
    const at = this.gapOf(tokens, fix);
    return at < 0 ? null : [...tokens.slice(0, at), ...fix.heard, ...tokens.slice(at)];
  }

  // Where removed words were: behind the word or line that was before them.
  gapOf(tokens, { before, after }) {
    return tokens.includes(before) ? tokens.indexOf(before) + 1 : tokens.indexOf(after);
  }

  // Whether the user has selected one of these words, or has the cursor inside them.
  isInUse(words) {
    const { tokens, editor } = this.paper;
    if (!editor.isEditing) return false;
    const { starts, ends } = placesOf(tokens);
    const at = placeOf(tokens, words);
    const [first, last] = [starts[at], ends[at + words.length - 1]];
    const { start, end } = editor.box ?? editor.selection;
    return start < last && end > first;
  }

  // Harakat for words of a fix name the fix and the place in it. Returns which Word each entry is for.
  wordsFor(recording, given) {
    return given.map(({ id, part, text, ink }) => {
      if (part === undefined) return { word: recording[id], text, ink };
      const fix = this.all.find(({ heard }) => heard[0] === recording[id]);
      return { word: fix?.now[part], text, ink };
    });
  }

  // --- Marks on the page

  // After every change of the text: words that the user has changed since lose their marks.
  refresh() {
    const marks = new Map();
    for (const fix of this.all) {
      for (const [word, name] of this.marksOf(fix)) {
        marks.set(word.element, [...(marks.get(word.element) ?? []), name]);
      }
    }
    for (const [element, names] of this.marked) {
      element.classList.remove(...names.filter((name) => !marks.get(element)?.includes(name)));
    }
    for (const [element, names] of marks) element.classList.add(...names);
    this.marked = marks;
  }

  // Pairs of a word and its class. None if the fix cannot be made or taken back any more.
  marksOf(fix) {
    const { tokens } = this.paper;
    if (fix.state === SUGGESTED) {
      return placeOf(tokens, fix.heard) < 0 ? [] : fix.heard.map((word) => [word, "suggested"]);
    }
    if (fix.state !== MADE || fix.isAccepted) return []; // what the user has asked for needs no mark
    if (fix.now.length) return placeOf(tokens, fix.now) < 0 ? [] : fix.now.map((word) => [word, "corrected"]);
    const at = this.gapOf(tokens, fix);
    if (tokens[at - 1]?.text) return [[tokens[at - 1], "cut-behind"]];
    if (at >= 0 && tokens[at]?.text) return [[tokens[at], "cut-before"]];
    return [];
  }

  // The fixes that a word is marked for.
  of(word) {
    return this.all.filter((fix) => this.marksOf(fix).some(([marked]) => marked === word));
  }

  isMade(fix) {
    return fix.state === MADE && (fix.now.length ? placeOf(this.paper.tokens, fix.now) : this.gapOf(this.paper.tokens, fix)) >= 0;
  }
}

const textOf = (words) => words.map(plainText).join(" ");
const keyOf = ({ heardText, text }) => `${heardText}\n${text}`;

// Where these words stand together, or -1 if one was changed or something was put between them.
function placeOf(tokens, words) {
  const at = tokens.indexOf(words[0]);
  return words.every((word, i) => at >= 0 && tokens[at + i] === word) ? at : -1;
}

// A list with other words in the place of `old`; the list itself if they are not in it, null if they are not
// together. A list from the history may end between them, because words that are dictated later are not in it.
function swap(tokens, old, now) {
  const at = tokens.indexOf(old[0]);
  if (at < 0) return old.some((word) => tokens.includes(word)) ? null : tokens;
  const count = Math.min(old.length, tokens.length - at);
  if (old.slice(0, count).some((word, i) => tokens[at + i] !== word)) return null;
  return [...tokens.slice(0, at), ...now, ...tokens.slice(at + count)];
}
