// One recording on the device. Looks like the WebSocket /ws/dictate of the server and sends the same messages in the
// same order (docs/ARCHITECTURE.md): `text` with ink, then `fix`, then `harakat`. A port of publish, draw and send in
// khatt/server/dictation.py; the recogniser itself is web/engine/browser-engine.js.

const INK_DEADLINE = 30; // ms; text goes out without ink after this long, and gets it later
const VARIANTS = 4; // different drawings of a repeated word
const ARABIC = "ar";
const SIGN_OF_LIFE = 2000; // ms between "working" messages while the recogniser is still being loaded after stop
const BEHIND = 0.5; // seconds of audio that wait to be recognised, at which harakat pause

export class DeviceSocket {
  // `parts` are { inker, words, speechFor(language), ownWords(), canAddHarakat(), log }.
  constructor(parts) {
    this.parts = parts;
    this.readyState = WebSocket.CONNECTING;
    this.waiting = []; // messages of the page, until the recogniser is ready
    this.inks = new Map(); // by text and seed; null: could not be drawn
    this.drawing = new Map(); // { promise, stop } of the words that are being drawn
    this.state = null; // the newest transcript: { settled, newest, times, isFinal, isBehind }
    this.sent = []; // the words that the page has
    this.isPublishing = false;
    this.isImproving = false;
    this.toImprove = null; // the newest state that was sent, but not yet searched for fixes
    this.isImproved = false; // the last fixes and harakat are out
    setTimeout(() => { // the page sets its handlers first
      if (this.readyState !== WebSocket.CONNECTING) return;
      this.readyState = WebSocket.OPEN;
      this.onopen?.();
    });
  }

  // --- From the page

  send(message) {
    if (this.readyState !== WebSocket.OPEN) return;
    if (!this.hasBegun) {
      this.hasBegun = true;
      this.start(message).catch((error) => this.fail(error));
    } else if (this.inner) {
      this.inner.send(message);
    } else {
      this.waiting.push(message);
      // Said and stopped before the recogniser was there: the page must not give up on it.
      if (typeof message === "string") this.life ??= setInterval(() => this.answer({ type: "working" }), SIGN_OF_LIFE);
    }
  }

  async start(message) {
    const { type, handwriting = null, language = ARABIC, harakat = false, fixes = true } = JSON.parse(message);
    const isRight = type === "start" && (handwriting === null || typeof handwriting === "string")
      && typeof harakat === "boolean" && typeof fixes === "boolean";
    if (!isRight) {
      this.refuse("bad_request");
      return;
    }
    this.handwriting = language === ARABIC ? handwriting : null; // it has only the Arabic letters
    if (this.handwriting !== null) {
      this.parts.inker.open(this.handwriting).catch((error) => this.parts.log("No ink for this recording", error));
    }
    const [engine, ownWords] = await Promise.all([this.parts.speechFor(language), this.parts.ownWords()]);
    if (this.readyState !== WebSocket.OPEN) return;
    const wantsHarakat = harakat && language === ARABIC && (await this.parts.canAddHarakat());
    await this.parts.words.ask("start", { language, wantsFixes: fixes, wantsHarakat, ownWords });
    const expected = fixes ? await this.parts.words.ask("expected", { language, ownWords }) : [];
    if (this.readyState !== WebSocket.OPEN) return;
    this.listen(engine);
    // `expected` is for a recogniser that can be told which phrases to expect; one that cannot ignores it.
    this.inner.onopen = () => {
      clearInterval(this.life); // from here on the engine says it
      this.inner.send(JSON.stringify({ type: "start", language, harakat: false, expected }));
      this.waiting.splice(0).forEach((one) => this.inner.send(one));
    };
  }

  // --- From the recogniser

  // The engine's own socket says when it works, fails or falls behind. Its `text` messages do not tell when the words were
  // spoken, which the search for fixes needs, so the words are taken from the answers of its worker.
  listen(engine) {
    this.inner = engine.connect({ onWork: ({ behind }) => (this.isBehind = behind > BEHIND) });
    const { id } = this.inner;
    this.hear = ({ data }) => {
      if (data.id === id && data.transcript) this.take(data.transcript, data.type === "finished");
    };
    engine.speech.addEventListener("message", this.hear);
    this.stopListening = () => engine.speech.removeEventListener("message", this.hear);
    this.inner.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      if (message.type === "text" || message.type === "harakat") return;
      this.answer(message);
      if (message.type === "error") this.close();
    };
    // It closes just before the last words arrive here. If none come, something went wrong.
    this.inner.onclose = () => setTimeout(() => !this.state?.isFinal && this.close());
  }

  take(transcript, isFinal) {
    this.state = { ...transcript, isFinal, isBehind: this.isBehind && !isFinal };
    this.publish();
  }

  // --- Text and ink

  // Sends the newest words whenever text or ink has changed. While it is busy it only remembers that there is more.
  async publish() {
    this.hasNews = true;
    if (this.isPublishing) return;
    this.isPublishing = true;
    while (this.hasNews && this.readyState === WebSocket.OPEN) {
      this.hasNews = false;
      const { state } = this;
      const words = withSeeds(state);
      await this.draw(words);
      this.sendText(words, state.isFinal);
      this.improve(state);
    }
    this.isPublishing = false;
    this.closeWhenDone();
  }

  // Starts drawing missing words and waits a moment for them.
  async draw(words) {
    if (this.handwriting === null) return;
    const wanted = new Map(words.map((word) => [keyOf(word), word]));
    for (const [key, { stop }] of this.drawing) {
      if (wanted.has(key)) continue;
      stop(); // the recogniser changed its mind
      this.drawing.delete(key);
    }
    for (const [key, word] of wanted) if (!this.inks.has(key) && !this.drawing.has(key)) this.drawWord(key, word);
    if (!this.drawing.size) return;
    const deadline = new Promise((resolve) => setTimeout(resolve, INK_DEADLINE));
    await Promise.race([deadline, Promise.all([...this.drawing.values()].map(({ promise }) => promise))]);
  }

  drawWord(key, { text, seed }) {
    const control = new AbortController();
    const job = { stop: () => control.abort() };
    this.drawing.set(key, job);
    job.promise = this.ink(text, seed, control.signal).then((ink) => {
      if (this.drawing.get(key) !== job) return;
      this.drawing.delete(key);
      this.inks.set(key, ink);
      this.publish();
    });
  }

  // The ink of a word, or null if it cannot be drawn: then it stays in the standard font.
  async ink(text, seed, signal) {
    if (this.handwriting === null) return null;
    try {
      return await this.parts.inker.draw(this.handwriting, text, seed, { isUrgent: true, signal });
    } catch (error) {
      if (!signal?.aborted) this.parts.log("Drawing a word failed", error);
      return null;
    }
  }

  // Sends the words from the first one that differs from what the page has.
  sendText(words, isFinal) {
    const now = words.map((word, id) => ({ id, text: word.text, settled: word.settled, ink: this.inks.get(keyOf(word)) ?? null }));
    let same = 0;
    while (same < Math.min(now.length, this.sent.length) && isSame(now[same], this.sent[same])) same++;
    if (same === now.length && same === this.sent.length && (!isFinal || this.isFinalSent)) return;
    this.sent = now;
    this.isFinalSent = isFinal;
    this.answer({ type: "text", settled_from: same, words: now.slice(same), final: isFinal });
  }

  // --- Fixes and harakat

  // Only the newest state is asked about, and only when the last answer is out, so nothing queues up on a slow device.
  async improve(state) {
    if (state === this.improved) return; // only its ink has changed
    this.improved = state;
    this.toImprove = state;
    if (this.isImproving) return;
    this.isImproving = true;
    while (this.toImprove && this.readyState === WebSocket.OPEN) {
      const next = this.toImprove;
      this.toImprove = null;
      const messages = await this.parts.words.ask("update", next).catch((error) => {
        this.parts.log("Fixes and harakat failed", error);
        return [];
      });
      for (const message of messages) await this.sendWithInk(message);
      this.isImproved = next.isFinal;
    }
    this.isImproving = false;
    this.closeWhenDone();
  }

  async sendWithInk(message) {
    const words = [];
    for (const { seed, ...word } of message.words) words.push({ ...word, ink: await this.ink(word.text, seed) });
    this.answer({ ...message, words });
  }

  // --- The end

  closeWhenDone() {
    if (this.isFinalSent && this.isImproved && !this.isPublishing && !this.drawing.size) this.close();
  }

  refuse(code, message = code) {
    this.answer({ type: "error", code, message });
    this.close();
  }

  fail(error) {
    this.parts.log("A recording could not start", error);
    this.refuse(typeof error.code === "string" ? error.code : "speech_failed", error.message);
  }

  answer(message) {
    if (this.readyState === WebSocket.OPEN) this.onmessage?.({ data: JSON.stringify(message) });
  }

  close() {
    if (this.readyState === WebSocket.CLOSED) return;
    this.readyState = WebSocket.CLOSED;
    clearInterval(this.life);
    this.stopListening?.();
    for (const { stop } of this.drawing.values()) stop();
    this.inner?.close();
    this.onclose?.();
  }
}

// The words of a transcript. The seed counts repeats, so a repeated word is not a copy.
function withSeeds({ settled, newest }) {
  const seen = new Map();
  return [...settled, ...newest].map((text, index) => {
    const count = seen.get(text) ?? 0;
    seen.set(text, count + 1);
    return { text, seed: count % VARIANTS, settled: index < settled.length };
  });
}

const keyOf = ({ text, seed }) => `${seed} ${text}`;
const isSame = (a, b) => a.text === b.text && a.settled === b.settled && a.ink?.src === b.ink?.src;
