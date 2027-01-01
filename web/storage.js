// The browser's storage. It can be full or switched off, and then even looking at it throws. The page
// must work without it, so nothing here throws; write() says whether it worked.
//
// Every account has its own entries: their names end with its id. Only the language belongs to the browser.
import { account } from "./account.js";

const SHARED = ["khatt-language"];
const MINE = account ? `@${account.id}` : "";

const nameOf = (key) => (SHARED.includes(key) ? key : key + MINE);

export function read(key, store = "localStorage") {
  try {
    return window[store].getItem(nameOf(key));
  } catch (error) {
    console.warn("The browser's storage cannot be read", error);
    return null;
  }
}

// A value of null removes the key.
export function write(key, value, store = "localStorage") {
  try {
    if (value === null) window[store].removeItem(nameOf(key));
    else window[store].setItem(nameOf(key), value);
    return true;
  } catch (error) {
    console.warn("The browser's storage cannot be written", error);
    return false;
  }
}

// The keys of this account, without its id.
export function keys(store = "localStorage") {
  try {
    const all = Object.keys(window[store]).filter((key) => !SHARED.includes(key));
    if (!account) return all;
    return all.filter((key) => key.endsWith(MINE)).map((key) => key.slice(0, -MINE.length));
  } catch (error) {
    console.warn("The browser's storage cannot be read", error);
    return [];
  }
}

// Removes everything that this browser keeps for the account.
export function forgetAll() {
  for (const store of ["localStorage", "sessionStorage"]) keys(store).forEach((key) => write(key, null, store));
}

// What this browser kept before Murmurink had accounts, the text above all, goes to the owner: until then the owner's
// data and everybody's were the same. Runs before anything else reads the storage.
function adoptOld() {
  try {
    for (const key of Object.keys(localStorage)) {
      if (!key.startsWith("khatt-") || key.includes("@") || SHARED.includes(key)) continue;
      if (localStorage.getItem(key + MINE) === null) localStorage.setItem(key + MINE, localStorage.getItem(key));
      localStorage.removeItem(key);
    }
  } catch (error) {
    console.warn("What the browser kept before cannot be taken over", error);
  }
}

if (account?.role === "owner") adoptOld();
