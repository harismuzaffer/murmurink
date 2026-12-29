// Khatt without a server. `api` answers like web/api.js, and connect() gives something that is used like the WebSocket of
// the server, so the page can work with either. docs/tickets/O1.md describes the interface.
//
//   const khatt = await DeviceKhatt.open({ folder: "/engine-files/" });
//   await khatt.api.handwritings();
//   await khatt.useLanguage("ar", { onProgress });   // downloads the recogniser the first time
//   const socket = khatt.connect();
import { BrowserEngine } from "../browser-engine.js";
import { callWorker } from "../calls.js";
import { EngineFiles } from "../files.js";
import { Inker } from "../ink/inker.js";
import { hasSpace } from "../like-python.js";
import { pack, unpack } from "../store/backup.js";
import { problem } from "../store/problems.js";
import { Saved, keepSafe, storageRoom } from "../store/saved.js";
import { Problem } from "../../problem.js";
import { DeviceSocket } from "./recording.js";

const LANGUAGES = ["ar", "en", "ur"];
const HARAKAT = { program: "harakat-engine", model: "harakat", characters: "characters" }; // names in the manifest
const MOST_MARKED = 200; // words in one call

export class DeviceKhatt {
  // `folder` is the address of models/browser/, `database` the name of the storage. Throws a Problem if this browser cannot
  // keep anything.
  static async open({ folder = "/engine-files/", database = "khatt" } = {}) {
    const khatt = new DeviceKhatt();
    khatt.folder = folder;
    khatt.saved = await Saved.open(database);
    khatt.inker = new Inker(database);
    khatt.words = callWorker(new URL("./words-worker.js", import.meta.url));
    khatt.speech = null; // { language, engine }: a promise of the recogniser for one language
    khatt.harakat = null; // a promise: the model is loaded when it is first needed
    khatt.api = khatt.makeApi();
    return khatt;
  }

  makeApi() {
    const { saved, inker } = this;
    return {
      abilities: () => this.abilities(),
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
    };
  }

  // --- As the server

  // What can be used. Without a connection these are the languages of the last visit.
  async abilities() {
    const files = await EngineFiles.open(this.folder);
    return {
      languages: LANGUAGES.filter((language) => files.has(language)),
      harakat: Object.values(HARAKAT).every((name) => files.has(name)),
      fixes: true,
    };
  }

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
    try {
      await this.loadHarakat();
      return await this.words.ask("addHarakat", words);
    } catch (error) {
      throw new Problem("harakat_failed", { cause: error });
    }
  }

  // --- Getting ready

  // Loads the recogniser of a language in the place of another one. onProgress(done, total) counts downloaded bytes.
  useLanguage(language, { onProgress } = {}) {
    if (this.speech?.language === language) return this.speech.engine;
    const before = this.speech?.engine;
    const load = async () => {
      (await before?.catch(() => null))?.close(); // first, because two of them take twice the memory
      return BrowserEngine.load({ folder: this.folder, language, onProgress });
    };
    const mine = { language, engine: load() };
    this.speech = mine;
    mine.engine.catch(() => {
      if (this.speech === mine) this.speech = null; // so that the next call tries again
    });
    return mine.engine;
  }

  loadHarakat({ onProgress } = {}) {
    this.harakat ??= this.readHarakat(onProgress).catch((error) => {
      this.harakat = null;
      throw error;
    });
    return this.harakat;
  }

  async readHarakat(onProgress) {
    const files = await EngineFiles.open(this.folder);
    const blobs = await files.load(Object.values(HARAKAT), onProgress);
    await this.words.ask("loadHarakat", Object.fromEntries(Object.entries(HARAKAT).map(([part, name]) => [part, blobs[name]])));
  }

  // --- Dictation

  connect() {
    this.socket?.close(); // only one recording at a time
    this.socket = new DeviceSocket({
      inker: this.inker,
      words: this.words,
      speechFor: (language) => (LANGUAGES.includes(language) ? this.useLanguage(language) : Promise.reject(new Problem("bad_request"))),
      ownWords: () => this.saved.words().catch((error) => {
        console.error("The user's own words could not be read", error);
        return [];
      }),
      canAddHarakat: () => this.loadHarakat().then(() => true, (error) => {
        console.error("No harakat for this recording", error);
        return false;
      }),
      log: (what, error) => console.warn(what, error),
    });
    return this.socket;
  }

  // --- Only on the device

  // A new handwriting from what was learned: { profile, ink } are the bytes of profile.json and ink.npz.
  async addHandwriting({ name, pages, profile, ink }) {
    await this.inker.check({ profile, ink });
    return this.saved.add({ name, pages, profile, ink });
  }

  // { file, name }: a Blob for a download, and its name.
  async exportHandwriting(id) {
    return pack(await this.saved.handwriting(id), await this.saved.files(id));
  }

  // Brings back an exported file as a new handwriting. Throws a Problem if it is anything else.
  async importHandwriting(file) {
    const { profile, ink, ...details } = await unpack(file);
    try {
      await this.inker.check({ profile, ink });
    } catch (error) {
      throw problem("bad_backup", error);
    }
    return this.saved.add({ ...details, profile, ink });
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
