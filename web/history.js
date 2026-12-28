// What the user did to the text, so that it can be undone.
//
// A step holds the tokens before and after a change. Everything else that changes the page only adds tokens at
// the end (dictated words), so whatever is there beyond the step's own tokens is kept when it is undone.
// Titles, and lines added behind words that may still change, are steps that know how to undo themselves.
const MOST = 300; // steps

export class History {
  constructor() {
    this.done = [];
    this.undone = [];
  }

  // With `joins` the change belongs to the last step, like the letters of one word.
  add(before, after, joins) {
    this.undone = [];
    const last = this.done.at(-1);
    if (joins && last?.after) {
      last.before = [...last.before, ...before.slice(last.after.length)];
      last.after = after;
      return;
    }
    this.push({ before, after });
  }

  // `undo` and `redo` take the tokens of the page and return what they become.
  addAct(undo, redo) {
    this.undone = [];
    this.push({ undo, redo });
  }

  push(step) {
    this.done.push(step);
    if (this.done.length > MOST) this.done.shift();
  }

  // Both return the tokens to show, or null if there is nothing to do.
  undo(tokens) {
    const step = this.done.pop();
    if (!step) return null;
    this.undone.push(step);
    return step.undo ? step.undo(tokens) : [...step.before, ...tokens.slice(step.after.length)];
  }

  redo(tokens) {
    const step = this.undone.pop();
    if (!step) return null;
    this.done.push(step);
    return step.redo ? step.redo(tokens) : [...step.after, ...tokens.slice(step.before.length)];
  }

  get last() {
    return this.done.at(-1);
  }
}
