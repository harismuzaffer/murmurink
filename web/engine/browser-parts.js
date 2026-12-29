// What Khatt needs besides drawing, corrections and storage, done by this browser itself: speech, harakat and learning.
// native-engine.js has the same four functions for the Android app, where the phone's own programs do it.
import { BrowserEngine } from "./browser-engine.js";
import { callWorker } from "./calls.js";
import { EngineFiles } from "./files.js";

export { learnHandwriting } from "./learning/learn.js";

const FOLDER = "/engine-files/"; // models/browser/
const LANGUAGES = ["ar", "en", "ur"];
const HARAKAT = { program: "harakat-engine", model: "harakat", characters: "characters" }; // names in the manifest

// What can be used. Without a connection these are the languages of the last visit. This recogniser cannot notice that
// somebody goes over to another language.
export async function abilities() {
  const files = await EngineFiles.open(FOLDER);
  return {
    languages: LANGUAGES.filter((language) => files.has(language)),
    harakat: Object.values(HARAKAT).every((name) => files.has(name)),
    notice: false,
  };
}

// The recogniser for one language. onProgress(done, total) counts downloaded bytes.
export function loadEngine({ language, onProgress }) {
  return BrowserEngine.load({ folder: FOLDER, language, onProgress });
}

let vowels = null; // a promise of the worker: the model is loaded when it is first needed

// The same words with harakat.
export async function addHarakat(words) {
  vowels ??= startVowels().catch((error) => {
    vowels = null; // so that the next call tries again
    throw error;
  });
  return (await vowels).ask("add", words);
}

async function startVowels() {
  const blobs = await (await EngineFiles.open(FOLDER)).load(Object.values(HARAKAT));
  const worker = callWorker(new URL("./device/vowels-worker.js", import.meta.url));
  await worker.ask("load", Object.fromEntries(Object.entries(HARAKAT).map(([part, name]) => [part, blobs[name]])));
  return worker;
}
