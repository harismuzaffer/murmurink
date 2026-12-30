// Gets the spoken language ready before somebody speaks. With a server there is nothing to do. On the website without one
// it is a download of about 34 MB, once for each language: it begins only when the user has chosen the language or pressed
// the button, shows how far it is, and can be stopped. What has arrived by then stays, and the next try goes on from there.
import { missing, prepare } from "./backend.js";
import { LANGUAGES } from "./speech-options.js";
import { read, write } from "./storage.js";
import { localNumber, t } from "./strings.js";

const REMEMBER = "khatt-downloaded"; // languages that the user has downloaded: new versions of them need no question

const find = (id) => document.getElementById(id);

export class GettingReady {
  // getWishes() tells the language and whether harakat are wanted, say(key, values) and complain(problem) show a message,
  // onChange() is called when a download begins or ends.
  constructor({ getWishes, say, complain, onChange }) {
    Object.assign(this, { getWishes, say, complain, onChange });
    this.isNeeded = false; // the button starts a download first
    this.known = Promise.resolve(); // when it is clear whether something is needed
    this.progress = null; // [done, total] in bytes, while something is downloaded
    this.control = null; // stops the present work
    find("stop-download").addEventListener("click", () => this.stop());
  }

  get isDownloading() {
    return this.progress !== null;
  }

  // Whether the button must start a download instead of a recording.
  async mustAsk() {
    await this.known;
    return this.isNeeded;
  }

  async mustDownload() {
    return (await missing(this.getWishes())) > 0;
  }

  // `isChosen`: the user wants it now. Otherwise only what was downloaded once before is fetched without asking.
  // Problems are shown here, so this never rejects.
  async start({ isChosen = false } = {}) {
    this.control?.abort();
    const control = (this.control = new AbortController());
    const { signal } = control;
    const wishes = this.getWishes();
    const { language } = wishes;
    const name = LANGUAGES[language];
    let bytes = 0;
    let isKnown;
    this.known = new Promise((resolve) => (isKnown = resolve));
    try {
      bytes = await missing(wishes);
      if (signal.aborted) return;
      this.isNeeded = bytes > 0 && !isChosen && !downloaded().includes(language);
      isKnown();
      if (this.isNeeded) {
        this.say("firstDownload", { name, get size() { return inMegabytes(bytes); } }); // in the digits of the page's language
        return;
      }
      if (bytes) {
        this.show([0, bytes]);
        this.say("downloading", { name });
      }
      const onProgress = (...progress) => bytes && !signal.aborted && this.show(progress);
      const { isKept } = await prepare(wishes, { signal, onProgress });
      if (signal.aborted || !bytes) return;
      if (isKept) write(REMEMBER, JSON.stringify([...new Set([...downloaded(), language])]));
      this.say(isKept ? "languageReady" : "readyNotKept", { name });
    } catch (problem) {
      if (signal.aborted) return;
      this.isNeeded = bytes > 0;
      this.complain(problem);
    } finally {
      isKnown();
      if (this.control === control) this.finish();
    }
  }

  stop() {
    this.control?.abort();
    this.isNeeded = true;
    this.finish();
    this.say("downloadStopped");
    find("speak").focus(); // the button that had the focus is gone
  }

  finish() {
    this.control = null;
    this.show(null);
  }

  show(progress) {
    const wasDownloading = this.isDownloading;
    this.progress = progress;
    this.translate();
    if (wasDownloading !== this.isDownloading) this.onChange();
  }

  translate() {
    for (const id of ["download", "stop-download"]) find(id).hidden = !this.isDownloading;
    if (!this.isDownloading) return;
    const [done, total] = this.progress;
    find("download-size").textContent = t("downloadSize", { done: inMegabytes(done), total: inMegabytes(total) });
    find("download").querySelector("progress").value = done / total;
  }
}

const inMegabytes = (bytes) => localNumber(Math.ceil(bytes / 1e6));

function downloaded() {
  try {
    const languages = JSON.parse(read(REMEMBER));
    return Array.isArray(languages) ? languages : [];
  } catch {
    return []; // damaged: then the page asks once more
  }
}
