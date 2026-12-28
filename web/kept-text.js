// The page's text in the browser's storage, so that a reload or a crash does not lose it.
//
// Every tab has its own entry, and holds a lock with the entry's name while it is open. A new tab takes
// over the newest entry that no tab holds: the text of a tab that was closed, or of a browser that crashed.
import { keys, read, write } from "./storage.js";

const PREFIX = "khatt-text"; // entries: this and the time they were made; also this tab's note of its entry
const PATIENCE = 1000; // ms; after a reload the browser may take a moment to release the lock

export class KeptText {
  // Returns the text to start with.
  async open() {
    this.entry = (await this.ownEntry()) ?? (await this.leftEntry()) ?? (await this.newEntry());
    write(PREFIX, this.entry, "sessionStorage"); // survives a reload, and belongs to this tab only
    return read(this.entry) ?? "";
  }

  // Returns whether the text could be stored.
  save(text) {
    return write(this.entry, text || null);
  }

  // The entry from before a reload. A duplicated tab names it too, but the first tab holds the lock.
  async ownEntry() {
    const entry = read(PREFIX, "sessionStorage");
    return entry && (await hold(entry, { signal: AbortSignal.timeout(PATIENCE) })) ? entry : null;
  }

  async leftEntry() {
    const entries = keys().filter((key) => key.startsWith(PREFIX)).sort().reverse(); // newest first
    for (const entry of entries) {
      if (await hold(entry, { ifAvailable: true })) return entry;
    }
    return null;
  }

  async newEntry() {
    const entry = `${PREFIX}-${Date.now()}-${crypto.randomUUID()}`;
    await hold(entry, { ifAvailable: true });
    return entry;
  }
}

// Take the lock until this tab is closed or reloaded; resolves to false if another tab has it.
function hold(name, options) {
  return new Promise((resolve) => {
    const keep = (lock) => {
      resolve(lock !== null);
      return lock && new Promise(() => {}); // never settles, so the lock stays
    };
    navigator.locks.request(name, options, keep).catch((error) => {
      if (error.name !== "TimeoutError") console.warn("The browser refused a lock", error);
      resolve(false);
    });
  });
}
