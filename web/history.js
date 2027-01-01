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

  // A change by Murmurink itself, which may come while the user is typing. The letters before and after it must stay
  // one step, so it goes below that step. `change` makes the same change in the lists of the other steps; it
  // returns null for a list in which it is not possible.
  addBelow(act, change, isTyping) {
    const adapt = (step) => {
      if (!step.after) return true;
      const [before, after] = [change(step.before), change(step.after)];
      if (!before || !after) return false;
      Object.assign(step, { before, after });
      return true;
    };
    const lost = this.undone.findLastIndex((step) => !adapt(step));
    this.undone.splice(0, lost + 1); // the steps above that one can still be done again
    const typed = isTyping && this.last && adapt(this.last) ? this.done.pop() : null;
    this.push(act);
    if (typed) this.push(typed);
  }

  // Drop a step whose change has gone away by itself.
  forget(step) {
    this.done = this.done.filter((one) => one !== step);
    this.undone = this.undone.filter((one) => one !== step);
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
