// The buttons New line, New paragraph and Title. They act where the cursor is, or behind all words that are
// shown if the cursor is not in the text, also while somebody speaks.
import { isLine, placesOf, tokenAt } from "./tokens.js";

export class Layout {
  constructor(editor) {
    this.editor = editor;
  }

  newLine() {
    this.addBreak(() => 1);
  }

  // One empty line, or one more if there is one already.
  newParagraph() {
    this.addBreak((breaks) => Math.max(1, 2 - breaks));
  }

  // `wanted` tells from the line breaks that are already there how many to add.
  addBreak(wanted) {
    if (this.editor.field.readOnly) return;
    this.editor.finishComposing();
    if (!this.editor.isEditing) {
      this.editor.isTyping = false;
      const { shown } = this.editor.paper;
      const lastWord = shown.findLastIndex((token) => token.text);
      this.editor.paper.addLines(wanted(shown.slice(lastWord + 1).filter(isLine).length));
      this.editor.onChange();
      return;
    }
    // A selected word starts the new line. It must not be replaced: only typing does that.
    this.editor.box = null;
    this.editor.select(this.editor.selection.start);
    const before = this.editor.known.slice(0, this.editor.selection.start).match(/[\n ]*$/)[0];
    const breaks = wanted(before.split("\n").length - 1);
    this.editor.breakLine(breaks);
    this.editor.onPlace();
  }

  // Make the selected lines titles, or normal lines if they all are titles.
  toggleTitle() {
    if (this.editor.field.readOnly) return;
    this.editor.finishComposing();
    const lines = this.chosenLines();
    const old = lines.map((line) => line.title);
    const title = !this.isTitle;
    const change = (titleOf) => (tokens) => {
      lines.forEach((line, i) => (line.title = titleOf(i)));
      return tokens;
    };
    change(() => title)();
    this.editor.history.addAct(change((i) => old[i]), change(() => title));
    this.editor.isTyping = false;
    this.editor.box = null;
    this.editor.paper.refresh();
    if (this.editor.isEditing) this.editor.marks.mustShowCursor = true;
    else this.editor.paper.scrollToEnd();
    this.editor.onChange();
    this.editor.onPlace();
  }

  get isTitle() {
    return this.chosenLines().every((line) => line.title);
  }

  chosenLines() {
    return this.editor.isEditing ? this.selectedLines() : [this.editor.paper.lastLine];
  }

  selectedLines() {
    const { tokens } = this.editor.paper;
    const places = placesOf(tokens);
    const { start, end } = this.editor.selection;
    const first = tokens.slice(0, tokenAt(tokens, places, start) + 1).findLastIndex(isLine);
    return tokens.slice(first, tokenAt(tokens, places, end) + 1).filter(isLine);
  }
}
