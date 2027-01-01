// What Murmurink needs besides drawing, corrections and storage, done by this browser itself: speech, harakat and learning.
// native-engine.js has the same four functions for the Android app, where the phone's own programs do it.
import { Problem } from "../problem.js";
import { canRun } from "./abilities.js";
import { BrowserEngine } from "./browser-engine.js";
import { callWorker } from "./calls.js";
import { EngineFiles } from "./files.js";
import { learnable } from "./learning/files.js";

export { learnHandwriting } from "./learning/learn.js";

const FOLDER = "/engine-files/"; // models/browser/
const LEARNING_FOLDER = "/learning-files/"; // models/browser-learning/
const LANGUAGES = ["ar", "en", "ur"];
const DETECTOR = "detector"; // names the language of a sound
const HARAKAT = { program: "harakat-engine", model: "harakat", characters: "characters" }; // names in the manifest

// What can be used; `hands` are the languages whose handwriting can be learned. Without a connection these are the languages of
// the last visit.
export async function abilities() {
  const files = await EngineFiles.open(FOLDER);
  const languages = offered(files);
  return {
    languages,
    hands: await learnable(LEARNING_FOLDER),
    harakat: Object.values(HARAKAT).every((name) => files.has(name)),
    notice: files.has(DETECTOR) && languages.length > 1,
  };
}

const offered = (files) => LANGUAGES.filter((language) => files.has(language));

// Languages that are not downloaded, with the bytes that it takes to follow the speaker into them.
export async function downloads() {
  const files = await EngineFiles.open(FOLDER);
  const sizes = {};
  for (const language of offered(files)) {
    if (await files.missing([language])) sizes[language] = await files.missing([...BrowserEngine.filesFor(language), DETECTOR]);
  }
  return sizes;
}

// Bytes to download before `language` (or null) and, if wanted, harakat can be used, and the speaker be followed into other
// languages: `follow` as for loadFollowing().
export async function missing({ language, harakat, follow }) {
  checkBrowser();
  const files = await EngineFiles.open(FOLDER);
  return files.missing([...new Set([
    ...(language ? BrowserEngine.filesFor(language) : []), ...(harakat ? Object.values(HARAKAT) : []), ...(await toFollow(files, follow)),
  ])]);
}

// The files that recordings in `from` need to follow the speaker: into each language that the browser has already, and into
// `also`, which the user wants to add. None if there is nothing to follow into.
async function toFollow(files, { from, also = null, isWanted }) {
  if (!isWanted || !files.has(DETECTOR)) return [];
  const others = [];
  for (const language of offered(files)) {
    if (language !== from && (language === also || !(await files.missing([language])))) others.push(language);
  }
  return others.length ? [DETECTOR, "voice", ...others] : [];
}

// Gets them: { files, isKept }, where `files` are Blobs by name for BrowserEngine.follow(), or null. The other options are
// those of loadEngine.
export async function loadFollowing(follow, { onProgress, signal } = {}) {
  const files = await EngineFiles.open(FOLDER);
  const blobs = await files.load(await toFollow(files, follow), onProgress, signal);
  return { files: DETECTOR in blobs ? blobs : null, isKept: files.isKept };
}

// The recogniser for one language. onProgress(done, total) counts downloaded bytes, `signal` stops the download.
export async function loadEngine({ language, onProgress, signal }) {
  checkBrowser();
  return BrowserEngine.load({ folder: FOLDER, language, onProgress, signal }).catch((error) => inPlainWords(error, signal));
}

// The user must not read what a program says about itself, such as "the worker did not start".
function inPlainWords(error, signal) {
  if (error instanceof Problem || error.code || signal?.aborted) throw error;
  console.error(error);
  throw new Problem("engine_broken");
}

// Told before anything is downloaded: such a browser could not use it.
function checkBrowser() {
  const needed = ["DecompressionStream", "CompressionStream", "AudioWorkletNode", "indexedDB"];
  if (!canRun() || !needed.every((name) => name in globalThis)) throw new Problem("browser_too_old");
}

let vowels = null; // a promise of the worker: the model is loaded when it is first needed

// The same words with harakat.
export async function addHarakat(words) {
  return (await loadHarakat()).ask("add", words);
}

// Gets them ready before the first words. The options are those of loadEngine.
export function loadHarakat(options) {
  vowels ??= startVowels(options).catch((error) => {
    vowels = null; // so that the next call tries again
    throw error;
  });
  return vowels;
}

async function startVowels({ onProgress, signal } = {}) {
  const blobs = await (await EngineFiles.open(FOLDER)).load(Object.values(HARAKAT), onProgress, signal);
  const worker = callWorker(new URL("./device/vowels-worker.js", import.meta.url));
  await worker.ask("load", Object.fromEntries(Object.entries(HARAKAT).map(([part, name]) => [part, blobs[name]])))
    .catch(inPlainWords);
  return worker;
}
