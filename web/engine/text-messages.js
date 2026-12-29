// Turns transcripts into the `text` messages that the server sends (docs/ARCHITECTURE.md), so that the page needs no
// second way to read them. `ink` is always null here: drawing stays on the server.

export class TextMessages {
  constructor() {
    this.settled = 0; // how many settled words are out; they never change
    this.sent = []; // the words after them
  }

  // The message for a transcript, with the words from the first one that changed; null if none did.
  next({ settled, newest }, isFinal = false) {
    const from = this.settled;
    const words = [...settled.slice(from), ...newest].map((text, index) => (
      { id: from + index, text, settled: from + index < settled.length, ink: null }));
    let same = 0;
    while (same < Math.min(words.length, this.sent.length) && isSame(words[same], this.sent[same])) same++;
    if (same === words.length && same === this.sent.length && !isFinal) return null;
    this.settled = settled.length;
    this.sent = words.slice(settled.length - from);
    return { type: "text", settled_from: from + same, words: words.slice(same), final: isFinal };
  }
}

const isSame = (a, b) => a.text === b.text && a.settled === b.settled;
