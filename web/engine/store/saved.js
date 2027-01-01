// Everything of the user that is kept in the browser: handwritings, own words and settings. This is the only copy, so
// every change is one transaction: it happens as a whole or not at all, also when the browser crashes or is full.
//
// Works in a page and in a worker. Every method throws a Problem that the user can act on; see problems.js.
import { length, tidy } from "../like-python.js";
import { Problem } from "../../problem.js";
import { problem, storageProblem } from "./problems.js";

const VERSION = 1; // of the database
const HANDWRITINGS = "handwritings"; // { id, name, created, pages }
const FILES = "files"; // { id, profile, ink }: the bytes of profile.json and ink.npz, apart, so that a list is quick
const SETTINGS = "settings"; // any value by its name
const WORDS = "own-words";

const LONGEST_NAME = 40;
const MOST_WORDS = 500; // the limits of murmurink/server/own_words.py
const MOST_HEARD = 10;
const LONGEST_WORD = 60;

export class Saved {
  // Throws a Problem if this browser cannot keep anything.
  static async open(name = "khatt") {
    const saved = Saved.later(name);
    await saved.connect();
    return saved;
  }

  // Opens the storage only when it is first used, so that a problem with it is told there.
  static later(name = "khatt") {
    const saved = new Saved();
    saved.name = name;
    saved.database = null;
    return saved;
  }

  async connect() {
    try {
      this.database = await openDatabase(this.name);
    } catch (error) {
      throw storageProblem(error);
    }
    // Another tab brings a newer version, or the user deletes the data of the site.
    const forget = () => {
      this.database?.close();
      this.database = null;
    };
    this.database.onversionchange = forget;
    this.database.onclose = forget;
  }

  // Runs `work` in one transaction, and waits until its changes are on the disk. `work` returns a request or nothing.
  async run(stores, mode, work) {
    if (!this.database) await this.connect();
    try {
      return await new Promise((resolve, reject) => {
        const transaction = this.database.transaction(stores, mode, { durability: "strict" });
        let request;
        transaction.oncomplete = () => resolve(request?.result);
        transaction.onabort = () => reject(transaction.error ?? request?.error);
        try {
          request = work(...stores.map((store) => transaction.objectStore(store)));
        } catch (error) {
          transaction.abort(); // or the changes before the error would stay
          reject(error);
        }
      });
    } catch (error) {
      throw storageProblem(error);
    }
  }

  close() {
    this.database?.close();
    this.database = null;
  }

  // --- Handwritings

  // Every saved handwriting, oldest first: [{ id, name, created, pages, language }], `created` in seconds as on
  // the server.
  async handwritings() {
    const all = await this.run([HANDWRITINGS], "readonly", (store) => store.getAll());
    return all.map((one) => ({ language: "ar", ...one })) // before Urdu, none said it
      .sort((a, b) => a.created - b.created);
  }

  async handwriting(id) {
    const found = await this.run([HANDWRITINGS], "readonly", (store) => store.get(String(id)));
    if (!found) throw new Problem("not_found");
    return found;
  }

  // What was learned: { profile, ink } in bytes. readProfile() must check them before they are used.
  async files(id) {
    const found = await this.run([FILES], "readonly", (store) => store.get(String(id)));
    if (!found) throw new Problem("not_found");
    return { profile: found.profile, ink: found.ink };
  }

  // Keep a new handwriting. The caller has checked `profile` and `ink` with readProfile().
  async add({ name, pages, language = "ar", created = Date.now() / 1000, profile, ink }) {
    const details = { id: newId(), name: cleanName(name), created, pages, language };
    await this.run([HANDWRITINGS, FILES], "readwrite", (handwritings, files) => {
      handwritings.add(details);
      files.add({ id: details.id, profile, ink });
    });
    return details;
  }

  // Keep what a backup of everything holds and is not here yet. As above for the handwritings; the words join those that are
  // here. Gives the new { handwritings, words }.
  async addAll(handwritings, words) {
    const added = [];
    const known = await this.handwritings();
    for (const { name, pages, created, language = "ar", profile, ink } of handwritings) {
      const same = known.filter((one) => one.created === created);
      const isHere = (await Promise.all(same.map((one) => this.files(one.id)))).some((files) => isSame(files.ink, ink));
      if (!isHere) added.push({ details: { id: newId(), name: cleanName(name), created, pages, language }, profile, ink });
    }
    const [all, news] = joined(await this.words(), words);
    await this.run([HANDWRITINGS, FILES, SETTINGS], "readwrite", (hands, files, settings) => {
      for (const { details, profile, ink } of added) {
        hands.add(details);
        files.add({ id: details.id, profile, ink });
      }
      if (news) settings.put(cleanWords(all), WORDS);
    });
    return { handwritings: added.map(({ details }) => details), words: news };
  }

  async rename(id, name) {
    const details = { ...(await this.handwriting(id)), name: cleanName(name) };
    await this.run([HANDWRITINGS], "readwrite", (store) => {
      // Asked again, because another tab may have deleted it meanwhile.
      const request = store.get(details.id);
      request.onsuccess = () => request.result && store.put(details);
    });
    return details;
  }

  async remove(id) {
    await this.handwriting(id);
    await this.run([HANDWRITINGS, FILES], "readwrite", (handwritings, files) => {
      handwritings.delete(id);
      files.delete(id);
    });
  }

  // --- Own words and settings

  async words() {
    return (await this.setting(WORDS)) ?? [];
  }

  // Takes the place of the old list. Returns the list as it is stored.
  async keepWords(words) {
    const cleaned = cleanWords(words);
    await this.keepSetting(WORDS, cleaned);
    keepSafe(); // may ask the user, so nothing waits for it
    return cleaned;
  }

  setting(name) {
    return this.run([SETTINGS], "readonly", (store) => store.get(name));
  }

  // Any value that a browser can store; undefined removes it.
  async keepSetting(name, value) {
    await this.run([SETTINGS], "readwrite", (store) => {
      if (value === undefined) store.delete(name);
      else store.put(value, name);
    });
  }
}

function openDatabase(name) {
  return new Promise((resolve, reject) => {
    if (typeof indexedDB === "undefined" || !indexedDB) throw problem("storage_refused");
    const request = indexedDB.open(name, VERSION);
    request.onupgradeneeded = () => {
      const database = request.result;
      database.createObjectStore(HANDWRITINGS, { keyPath: "id" });
      database.createObjectStore(FILES, { keyPath: "id" });
      database.createObjectStore(SETTINGS);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

// Asks the browser never to delete Murmurink's data by itself. Without that it may, when the device runs out of room; Safari
// also does after 7 days of use without a visit. Firefox asks the user, so call it after a click, for example when a
// handwriting is saved. Returns whether the data is safe now, but only when the user has answered: do not let anything
// wait for it. Only for a page, not for a worker.
export async function keepSafe() {
  try {
    return (await navigator.storage.persisted()) || (await navigator.storage.persist());
  } catch (error) {
    console.warn("The browser does not say whether it keeps the data", error);
    return false;
  }
}

// { used, room } in bytes, or null if the browser does not tell. Only a rough number, on purpose of the browsers.
export async function storageRoom() {
  try {
    const { usage, quota } = await navigator.storage.estimate();
    return { used: usage, room: quota - usage };
  } catch {
    return null;
  }
}

// The same form as on the server: 12 hexadecimal digits.
function newId() {
  return Array.from(crypto.getRandomValues(new Uint8Array(6)), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function cleanName(name) {
  const cleaned = typeof name === "string" ? tidy(name) : "";
  if (!cleaned || length(cleaned) > LONGEST_NAME) throw new Problem("bad_name");
  return cleaned;
}

// Own words as a tidy list of { text, heard }, or a Problem: the rules of murmurink/server/own_words.py.
export function cleanWords(words) {
  const isObject = (word) => typeof word === "object" && word !== null && !Array.isArray(word);
  if (!Array.isArray(words) || !words.every(isObject)) throw new Problem("bad_request");
  if (words.length > MOST_WORDS) throw new Problem("bad_own_words");
  return words.map(({ text, heard = [] }) => {
    const cleaned = cleanText(text);
    if (!Array.isArray(heard)) throw new Problem("bad_request");
    if (heard.length > MOST_HEARD) throw new Problem("bad_own_words");
    return { text: cleaned, heard: heard.map(cleanText) };
  });
}

// The words of two lists, and how many of the second one are new. A word in both keeps the misspellings of both.
function joined(words, others) {
  const all = new Map(words.map((word) => [word.text, word]));
  let news = 0;
  for (const { text, heard } of others) {
    const before = all.get(text);
    const together = [...new Set([...(before?.heard ?? []), ...heard])].slice(-MOST_HEARD);
    if (!before || together.length > before.heard.length) news++;
    all.set(text, { text, heard: together });
  }
  return [[...all.values()], news];
}

const isSame = (a, b) => a.length === b.length && a.every((byte, i) => byte === b[i]);

function cleanText(text) {
  if (typeof text !== "string") throw new Problem("bad_request");
  const cleaned = tidy(text);
  if (!cleaned || length(cleaned) > LONGEST_WORD) throw new Problem("bad_own_words");
  return cleaned;
}
