// The browser's storage. It can be full or switched off, and then even looking at it throws. The page
// must work without it, so nothing here throws; write() says whether it worked.

export function read(key, store = "localStorage") {
  try {
    return window[store].getItem(key);
  } catch (error) {
    console.warn("The browser's storage cannot be read", error);
    return null;
  }
}

// A value of null removes the key.
export function write(key, value, store = "localStorage") {
  try {
    if (value === null) window[store].removeItem(key);
    else window[store].setItem(key, value);
    return true;
  } catch (error) {
    console.warn("The browser's storage cannot be written", error);
    return false;
  }
}

export function keys(store = "localStorage") {
  try {
    return Object.keys(window[store]);
  } catch (error) {
    console.warn("The browser's storage cannot be read", error);
    return [];
  }
}
