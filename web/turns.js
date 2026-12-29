// Lines that start by themselves: where the speech goes over to a language of the other writing direction.
//
// Such a line stands before the first word in the new direction. Until that word is settled the recogniser may still
// decide that it was another language after all, and then the line goes away again. Each line is one step for undo.
import { isLine, Line } from "./tokens.js";
import { directionIn, directionOf } from "./word.js";

export class Turns {
  constructor(paper) {
    this.paper = paper;
    this.open = []; // {word, line, step, isRefused}: before words that may still change, in their order
  }

  // After the words of the recording have changed. Lines that are there already stay the same ones.
  update() {
    const words = this.wordsThatTurn();
    this.open.splice(words.length).forEach(({ step }) => this.history.forget(step));
    words.forEach((word, i) => {
      this.open[i] ??= this.make();
      this.open[i].word = word;
    });
  }

  wordsThatTurn() {
    const { tokens, recording, breaks } = this.paper;
    let direction = directionOfSpeech(tokens.slice(tokens.findLastIndex(isLine) + 1).filter(({ text }) => text));
    return recording.filter((word, i) => {
      if (word.onPage) return false;
      const before = breaks.some(({ count }) => count === i) ? null : direction; // null: the line is new anyway
      direction = directionIn(word.language) ?? direction;
      return before && direction !== before;
    });
  }

  make() {
    const line = new Line();
    const turn = { line, isRefused: false };
    turn.step = {
      undo: (tokens) => {
        turn.isRefused = true;
        return tokens.filter((token) => token !== line);
      },
      redo: (tokens) => {
        turn.isRefused = false;
        const at = tokens.indexOf(turn.word); // not there while the word may still change
        return at < 0 ? tokens : [...tokens.slice(0, at), line, ...tokens.slice(at)];
      },
    };
    // The steps before this one do not know the line, so nothing changes in them.
    this.history.addBelow(turn.step, (tokens) => tokens, this.paper.editor.isInStep);
    return turn;
  }

  // The line that starts before this word, as a list of one or none.
  before(word) {
    return this.open.filter((turn) => turn.word === word && !turn.isRefused).map(({ line }) => line);
  }

  // The word is settled now, and its line belongs to the text.
  settle(word) {
    const lines = this.before(word);
    this.open = this.open.filter((turn) => turn.word !== word);
    return lines;
  }

  get history() {
    return this.paper.editor.history;
  }
}

// The direction in which a line goes on: that of its last spoken word, otherwise that of its first letter.
function directionOfSpeech(words) {
  return directionIn(words.findLast(({ language }) => language)?.language) ?? directionOf(words);
}
