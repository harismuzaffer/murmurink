// One recording on the device. Looks like the WebSocket /ws/dictate of the server and sends the same messages in the
// same order (docs/ARCHITECTURE.md): `text` with ink, then `fix`, then `harakat`. A port of publish, draw and send in
// murmurink/server/dictation.py; the recogniser itself is web/engine/browser-engine.js.

const INK_DEADLINE = 30; // ms; text goes out without ink after this long, and gets it later
const VARIANTS = 4; // different drawings of a repeated word
const ARABIC = "ar";
const SIGN_OF_LIFE = 2000; // ms between "working" messages while the recogniser is still being loaded after stop
const BEHIND = 0.5; // seconds of audio that wait to be recognised, at which harakat pause

export class DeviceSocket {
  // `parts` are { inker, words, abilities(), speechFor(language, notice), ownWords(), addHarakat(words), log }.
  constructor(parts) {
    this.parts = parts;
    this.readyState = WebSocket.CONNECTING;
    this.waiting = []; // messages of the page, until the recogniser is ready
    this.hands = {}; // language: the handwriting that its words are drawn in
    this.inks = new Map(); // by language, text and seed; null: could not be drawn
    this.drawing = new Map(); // { promise, stop } of the words that are being drawn
    this.state = null; // the newest transcript: { settled, newest, times, languages, language, isFinal, isBehind }
    this.finished = 0; // so many first words are settled and out with their last ink: they are never looked at again
    this.seen = new Map(); // how often each text is among them
    this.sent = []; // the words after them that the page has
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
    const order = JSON.parse(message);
    const { type, language = ARABIC, harakat = false, fixes = true, notice = false } = order ?? {};
    const hands = handsOf(order);
    const isRight = type === "start" && hands
      && [harakat, fixes, notice].every((wish) => typeof wish === "boolean");
    const { languages, harakat: canMark } = isRight ? await this.parts.abilities() : {};
    if (!isRight || !languages.includes(language)) {
      this.refuse("bad_request");
      return;
    }
    if (this.readyState !== WebSocket.OPEN) return;
    this.language = language; // of the words, unless the recogniser says another one
    const mayBeArabic = language === ARABIC || notice;
    // Without `notice` no word will need the others. That of the spoken language is read first.
    this.hands = notice ? hands : language in hands ? { [language]: hands[language] } : {};
    const isOther = ([one]) => Number(one !== language);
    for (const [one, hand] of Object.entries(this.hands).sort((a, b) => isOther(a) - isOther(b))) {
      this.parts.inker.open(hand).catch((error) => this.parts.log(`No ink for the words in "${one}"`, error));
    }
    const [engine, ownWords] = await Promise.all([this.parts.speechFor(language, notice), this.parts.ownWords()]);
    if (this.readyState !== WebSocket.OPEN) return;
    const port = harakat && mayBeArabic && canMark ? this.openHarakat() : null;
    await this.parts.words.ask("start", { language, wantsFixes: fixes, harakat: port, ownWords }, port ? [port] : []);
    const spoken = notice ? languages : [language];
    const nothing = Object.fromEntries(spoken.map((one) => [one, []]));
    const { [language]: expected, ...others } = fixes ? await this.parts.words.ask("expected", { languages: spoken, ownWords }) : nothing;
    if (this.readyState !== WebSocket.OPEN) return;
    this.listen(engine);
    // `expected` is for a recogniser that can be told which phrases to expect; one that cannot ignores it.
    this.inner.onopen = () => {
      clearInterval(this.life); // from here on the engine says it
      this.inner.send(JSON.stringify({ type: "start", language, expected, notice, others }));
      this.waiting.splice(0).forEach((one) => this.inner.send(one));
    };
  }

  // The worker for the corrections asks here for harakat. Gives its end of the line.
  openHarakat() {
    const { port1, port2 } = new MessageChannel();
    port1.onmessage = async ({ data: words }) => {
      try {
        port1.postMessage({ marked: await this.parts.addHarakat(words) });
      } catch (error) {
        port1.postMessage({ reason: String(error) });
      }
    };
    this.harakat = port1;
    this.parts.addHarakat([]).catch((error) => this.parts.log("Harakat could not be got ready", error)); // before the first words
    return port2;
  }

  // --- From the recogniser

  // The engine's own socket says when it works, fails or falls behind. The words come apart from it, because its `text`
  // messages do not tell when they were spoken, which the search for fixes needs.
  listen(engine) {
    this.inner = engine.connect({
      onWork: ({ behind }) => (this.isBehind = behind > BEHIND),
      onTranscript: (transcript, isFinal) => this.take(transcript, isFinal),
    });
    this.inner.onmessage = ({ data }) => {
      const message = JSON.parse(data);
      if (message.type === "text" || message.type === "harakat") return;
      this.answer(message);
      if (message.type === "error") this.close();
    };
    // If it closes before the last words have come, something went wrong.
    this.inner.onclose = () => !this.state?.isFinal && this.close();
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
      const words = this.wordsOf(state);
      await this.draw(words);
      this.sendText(words, state);
      this.improve(state);
    }
    this.isPublishing = false;
    this.closeWhenDone();
  }

  // The words of a transcript after the finished ones. The seed counts repeats, so a repeated word is not a copy.
  wordsOf({ settled, newest, languages = [] }) {
    const seen = new Map();
    return [...settled.slice(this.finished), ...newest].map((text, index) => {
      const id = this.finished + index;
      const count = seen.get(text) ?? this.seen.get(text) ?? 0;
      seen.set(text, count + 1);
      return { id, text, seed: count % VARIANTS, settled: id < settled.length, language: languages[id] ?? this.language };
    });
  }

  // `words` are out.
  finish(words) {
    const isOpen = (word) => !word.settled || (this.hasInk(word) && !this.inks.has(keyOf(word)));
    const open = words.findIndex(isOpen);
    const finished = words.slice(0, open < 0 ? words.length : open);
    for (const { text } of finished) this.seen.set(text, (this.seen.get(text) ?? 0) + 1);
    this.finished += finished.length;
    this.sent = this.sent.slice(finished.length);
  }

  // Words of a language without a handwriting get no ink: that of another one has only some of their letters, and a mix of ink
  // and font looks untidy.
  hasInk({ language }) {
    return language in this.hands;
  }

  // Starts drawing missing words and waits a moment for them.
  async draw(words) {
    if (!Object.keys(this.hands).length) return;
    const wanted = new Map(words.filter((word) => this.hasInk(word)).map((word) => [keyOf(word), word]));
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

  drawWord(key, word) {
    const control = new AbortController();
    const job = { stop: () => control.abort() };
    this.drawing.set(key, job);
    job.promise = this.ink(word, control.signal).then((ink) => {
      if (this.drawing.get(key) !== job) return;
      this.drawing.delete(key);
      this.inks.set(key, ink);
      this.publish();
    });
  }

  // The ink of a word, or null if it cannot be drawn: then it stays in the standard font.
  async ink({ text, seed, language }, signal) {
    if (!this.hasInk({ language })) return null;
    try {
      return await this.parts.inker.draw(this.hands[language], text, seed, { isUrgent: true, signal });
    } catch (error) {
      if (!signal?.aborted) this.parts.log("Drawing a word failed", error);
      return null;
    }
  }

  // Sends the words from the first one that differs from what the page has.
  sendText(words, { isFinal, languages, language }) {
    const now = words.map((word) => ({
      id: word.id, text: word.text, settled: word.settled,
      ink: this.hasInk(word) ? this.inks.get(keyOf(word)) ?? null : null,
      ...(languages?.length && { language: word.language }), // only told if other languages are noticed
    }));
    let same = 0;
    while (same < Math.min(now.length, this.sent.length) && isSame(now[same], this.sent[same])) same++;
    const isKnown = same === now.length && same === this.sent.length && language === this.sentLanguage;
    if (isKnown && (!isFinal || this.isFinalSent)) return;
    this.answer({ type: "text", settled_from: this.finished + same, words: now.slice(same), final: isFinal, ...(language && { language }) });
    this.sent = now;
    this.sentLanguage = language;
    this.isFinalSent = isFinal;
    this.finish(words);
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
    // A fix is in the language of the words that it replaces, and harakat are for Arabic only.
    const language = message.type === "fix" ? this.state.languages?.[message.from] ?? this.language : ARABIC;
    const words = [];
    for (const { seed, ...word } of message.words) {
      words.push({ ...word, ink: await this.ink({ text: word.text, seed, language }) });
    }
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
    this.harakat?.close();
    for (const { stop } of this.drawing.values()) stop();
    this.inner?.close();
    this.onclose?.();
  }
}

// The handwriting for each language, or null if the start message is wrong. An older page names only the one for Arabic.
function handsOf(order) {
  const { handwriting = null, handwritings = handwriting === null ? {} : { [ARABIC]: handwriting } } = order ?? {};
  const isRight = handwritings && typeof handwritings === "object" && Object.values(handwritings).every((hand) => typeof hand === "string");
  return isRight ? handwritings : null;
}

const keyOf = ({ text, seed, language }) => `${language} ${seed} ${text}`;
const isSame = (a, b) => a.text === b.text && a.settled === b.settled && a.language === b.language && a.ink?.src === b.ink?.src;
