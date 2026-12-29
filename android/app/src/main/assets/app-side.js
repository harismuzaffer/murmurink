// Runs in the page before its own scripts, and tells the app three things the page need not know about: whether
// somebody is speaking, the language of the buttons, and which photos are no longer used. MainActivity.kt puts it there.
(() => {
  const RECORDING = ["starting", "listening"]; // of data-state of the speak button, set by web/app.js
  const tell = (message) => khattApp.postMessage(JSON.stringify(message));
  let isLeaving = false;

  function watch() {
    const speak = document.getElementById("speak");
    let was = null;
    const look = () => {
      const { state } = speak.dataset;
      if (!RECORDING.includes(state)) isLeaving = false;
      if (isLeaving && state === "listening") {
        isLeaving = false;
        speak.click(); // the same as pressing Stop: the last words still come
        return;
      }
      if (state === was) return;
      was = state;
      tell({ type: "speaking", on: RECORDING.includes(state) });
    };
    new MutationObserver(look).observe(speak, { attributeFilter: ["data-state"] });
    look();
    // The app calls this when it is left, or when a phone call takes the microphone.
    window.khattStop = () => {
      isLeaving = true;
      look();
    };

    const root = document.documentElement;
    const tellLanguage = () => tell({ type: "language", language: root.lang });
    new MutationObserver(tellLanguage).observe(root, { attributeFilter: ["lang"] });
    tellLanguage();
  }

  // web/handwritings.js gives every chosen photo an address, and takes it back once it is done with the photo.
  function watchPhotos() {
    const names = new Map(); // of the files, by address
    const { createObjectURL, revokeObjectURL } = URL;
    URL.createObjectURL = (thing) => {
      const address = createObjectURL.call(URL, thing);
      if (thing instanceof File) names.set(address, thing.name);
      return address;
    };
    URL.revokeObjectURL = (address) => {
      revokeObjectURL.call(URL, address);
      if (names.has(address)) tell({ type: "photo-dropped", name: names.get(address) });
      names.delete(address);
    };
  }

  watchPhotos();
  document.addEventListener("DOMContentLoaded", watch);
})();
