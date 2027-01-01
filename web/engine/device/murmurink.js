// Murmurink without a server. `api` answers like web/api.js, and connect() gives something that is used like the WebSocket of
// the server, so the page can work with either. docs/tickets/O1.md and A3.md describe the interface.
//
//   const khatt = DeviceMurmurink.create({ parts });      // web/engine/browser-parts.js or native-engine.js
//   await khatt.api.handwritings();
//   await khatt.useLanguage("ar", { onProgress });    // gets the recogniser ready
//   const socket = khatt.connect();
import { callWorker } from "../calls.js";
import { Inker } from "../ink/inker.js";
import { hasSpace, length } from "../like-python.js";
import { pack, packAll, unpack } from "../store/backup.js";
import { problem } from "../store/problems.js";
import { Saved, keepSafe, storageRoom } from "../store/saved.js";
import { Problem } from "../../problem.js";
import { Learning } from "./learning.js";
import { DeviceSocket } from "./recording.js";

const MOST_MARKED = 200; // words in one call
const LONGEST_WORD = 60; // letters; one endless "word" would keep the harakat busy for minutes

export class DeviceMurmurink {
  // `parts` do what needs a big model: speech, harakat and learning. `database` is the name of the storage.
  static create({ parts, database = "khatt" }) {
    const khatt = new DeviceMurmurink();
    khatt.parts = parts;
    khatt.saved = Saved.later(database);
    khatt.inker = new Inker(database);
    khatt.words = callWorker(new URL("./words-worker.js", import.meta.url));
    khatt.speech = null; // { language, engine, signal }: a promise of the recogniser for one language; `signal` stops its download
    khatt.hasHarakat = false; // their model is in memory
    khatt.following = null; // { from, files }: with what recordings in the language `from` follow the speaker; see parts.loadFollowing
    khatt.learning = new Learning({
      learn: parts.learnHandwriting, inker: khatt.inker, save: (learned) => khatt.addHandwriting(learned),
      makeRoom: () => khatt.makeRoom(),
    });
    khatt.api = khatt.makeApi();
    return khatt;
  }

  // The same, but throws a Problem at once if this browser cannot keep anything.
  static async open(options) {
    const khatt = DeviceMurmurink.create(options);
    await khatt.saved.connect();
    return khatt;
  }

  makeApi() {
    const { saved, inker, learning } = this;
    return {
      abilities: async () => ({ ...(await this.abilities()), fixes: true, downloads: await this.parts.downloads?.() }),
      addHarakat: (words) => this.addHarakat(words),
      ownWords: () => saved.words(),
      keepOwnWords: (words) => saved.keepWords(words),
      handwritings: () => saved.handwritings(),
      rename: (id, name) => saved.rename(id, name),
      remove: async (id) => {
        await saved.remove(id);
        await inker.forget(id);
        return null;
      },
      draw: (id, words) => this.draw(id, words),
      startLearning: async (pages, language) => learning.start(pages, language),
      learning: async (id) => learning.find(id),
      discard: async (id) => learning.discard(id),
      save: (id, name) => learning.keep(id, name),
      backup: async (id) => (await this.exportHandwriting(id)).file,
      backupAll: () => this.exportAll(),
      openBackup: (file) => this.importBackup(file),
    };
  }

  // What the parts can do. That does not change, so they are asked once.
  abilities() {
    this.able ??= this.parts.abilities().catch((error) => {
      this.able = null;
      throw error;
    });
    return this.able;
  }

  // --- As the server

  // Ink for a list of { text, seed }; null for a word that cannot be drawn. An empty list only gets the handwriting ready.
  async draw(id, words) {
    await this.inker.open(id);
    return Promise.all(words.map(({ text, seed }) => this.inker.draw(id, text, seed).catch((error) => {
      if (error instanceof Problem) throw error;
      console.error("Drawing a word failed", error); // the other words must still get their ink
      return null;
    })));
  }

  async addHarakat(words) {
    const isWord = (word) => typeof word === "string" && word !== "" && !hasSpace(word);
    if (!Array.isArray(words) || words.length > MOST_MARKED || !words.every(isWord)) throw new Problem("bad_request");
    const isShort = (word) => length(word) <= LONGEST_WORD;
    try {
      const marked = (await this.parts.addHarakat(words.filter(isShort))).values();
      return words.map((word) => (isShort(word) ? marked.next().value : word));
    } catch (error) {
      throw new Problem("harakat_failed", { cause: error });
    }
  }

  // --- Getting ready

  // Bytes to download for { language, harakat, notice, also }; what is in memory needs none. The app has everything.
  // `notice`: to follow the speaker into the other languages that are there. `also`: a language to add to those.
  async missing({ language, harakat, notice, also }) {
    if (!this.parts.missing) return 0;
    const isLoaded = this.speech?.language === language && this.speech.isLoaded;
    const follow = { from: language, also, isWanted: notice };
    return this.parts.missing({ language: isLoaded ? null : language, harakat: harakat && !this.hasHarakat, follow });
  }

  // Gets all of it ready. onProgress(done, total) counts the bytes of everything together. Resolves to { isKept }: whether
  // the browser has kept it for the next visit.
  async getReady({ language, harakat, notice, also }, { onProgress = () => {}, signal } = {}) {
    const total = await this.missing({ language, harakat, notice, also });
    let [before, now] = [0, 0]; // bytes
    const count = { signal, onProgress: (done) => onProgress(before + (now = done), total) };
    const next = () => ([before, now] = [before + now, 0]);
    const engine = await this.useLanguage(language, count);
    next();
    if (harakat && this.parts.loadHarakat) {
      try {
        await this.parts.loadHarakat(count);
        this.hasHarakat = true;
      } catch (error) { // speech works without them, and whatever adds them later tells the user about the problem
        if (!signal?.aborted) console.warn("Harakat could not be got ready", error);
      }
      next();
    }
    let isKept = engine.isKept ?? true;
    if (notice && this.parts.loadFollowing) {
      try {
        isKept = (await this.loadFollowing(language, also, count)) && isKept;
      } catch (error) {
        if (also) throw error; // the user waits for it
        if (!signal?.aborted) console.warn("The speaker cannot be followed now", error);
      }
    }
    return { isKept };
  }

  // Gives the recogniser what it needs to follow a speaker who begins in `language`. Resolves to whether the browser keeps it.
  async loadFollowing(language, also = null, options = {}) {
    const { files, isKept } = await this.parts.loadFollowing({ from: language, also, isWanted: true }, options);
    this.following = { from: language, files };
    if (this.speech?.language === language) (await this.speech.engine).follow(files);
    return isKept;
  }

  // The recogniser for a new recording. It may be needed in another language than the one that getReady() was called for.
  async speechFor(language, notice) {
    const engine = await this.useLanguage(language);
    if (notice && this.parts.loadFollowing && this.following?.from !== language) {
      try {
        await this.loadFollowing(language);
      } catch (error) {
        console.warn("The speaker cannot be followed now", error);
        this.following = { from: language, files: null }; // the next recording need not wait for it again
      }
    }
    return engine;
  }

  // In a browser, learning needs more memory than all the rest together, and a phone closes a page that takes too much. So the
  // recogniser goes meanwhile, if it can come back without a download. Resolves to the function that brings it back.
  async makeRoom() {
    const { speech } = this;
    const engine = this.parts.missing && (await speech?.engine.catch(() => null));
    if (!engine?.isKept || this.speech !== speech) return () => {};
    engine.close();
    this.speech = null;
    return () => {
      if (this.speech) return; // somebody has needed one meanwhile
      this.useLanguage(speech.language).catch((error) => console.warn("The recogniser did not come back yet", error));
    };
  }

  // Loads the recogniser of a language in the place of another one. onProgress(done, total) counts downloaded bytes, `signal`
  // stops the download.
  useLanguage(language, { onProgress, signal } = {}) {
    if (this.speech?.language === language && (this.speech.isLoaded || !this.speech.signal?.aborted)) return this.speech.engine;
    const before = this.speech?.engine;
    const load = async () => {
      (await before?.catch(() => null))?.close(); // first, because two of them take twice the memory
      const engine = await this.parts.loadEngine({ language, onProgress, signal });
      if (this.following?.from === language) engine.follow(this.following.files);
      return engine;
    };
    const mine = { language, engine: load(), signal, isLoaded: false };
    this.speech = mine;
    mine.engine.then(() => (mine.isLoaded = true), () => {
      if (this.speech === mine) this.speech = null; // so that the next call tries again
    });
    return mine.engine;
  }

  // --- Dictation

  connect() {
    this.socket?.close(); // only one recording at a time
    this.socket = new DeviceSocket({
      inker: this.inker,
      words: this.words,
      abilities: () => this.abilities(),
      speechFor: (language, notice) => this.speechFor(language, notice),
      ownWords: () => this.saved.words().catch((error) => {
        console.error("The user's own words could not be read", error);
        return [];
      }),
      addHarakat: (words) => this.parts.addHarakat(words),
      log: (what, error) => console.warn(what, error),
    });
    return this.socket;
  }

  // --- Only on the device

  // A new handwriting from what was learned: { profile, ink } are the bytes of profile.json and ink.npz.
  async addHandwriting({ name, pages, profile, ink }) {
    const language = await this.inker.check({ profile, ink });
    return this.saved.add({ name, pages, language, profile, ink });
  }

  // { file, name }: a Blob for a download, and its name.
  async exportHandwriting(id) {
    return pack(await this.saved.handwriting(id), await this.saved.files(id));
  }

  // Everything of the user, as a Blob.
  async exportAll() {
    const handwritings = [];
    for (const one of await this.saved.handwritings()) handwritings.push({ ...one, ...(await this.saved.files(one.id)) });
    return packAll(handwritings, await this.saved.words());
  }

  // Brings back a saved file of either kind: { handwritings, words, bad, isEverything }, with the new handwritings, the number of
  // new words, and the number of handwritings that cannot be read. Throws a Problem if the file is anything else.
  async importBackup(file) {
    const { handwritings, words, isEverything } = await unpack(file);
    const good = [];
    for (const one of handwritings) {
      try {
        good.push({ ...one, language: await this.inker.check(one) });
      } catch (error) {
        if (!isEverything) throw problem("bad_backup", error);
        console.warn("A handwriting in the backup cannot be read", error); // the others can
      }
    }
    const added = isEverything
      ? await this.saved.addAll(good, words)
      : { handwritings: [await this.saved.add(good[0])], words: 0 };
    keepSafe(); // may ask the user, so nothing waits for it
    return { ...added, bad: handwritings.length - good.length, isEverything };
  }

  // Whether the browser promises to keep the data. Firefox asks the user, so call this after a click.
  keepSafe() {
    return keepSafe();
  }

  storageRoom() {
    return storageRoom();
  }

  // Gives the memory back.
  async close() {
    this.socket?.close();
    this.inker.close();
    this.words.close();
    this.saved.close();
    (await this.speech?.engine.catch(() => null))?.close();
  }
}
