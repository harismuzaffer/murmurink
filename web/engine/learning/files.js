// The files of browser/learning/build.py: the program, the base font, and for each language a reader and its letters.
import { EngineFiles, FileProblem } from "../files.js";

const KEPT = "khatt-learning"; // name of the browser's cache
const LANGUAGES = ["ar", "ur"]; // English will come here with files of its own

// The names of the reader for a language and of its letters. The files for Arabic were there before all others.
export function readerFiles(language) {
  const ending = language === "ar" ? "" : `-${language}`;
  return { reader: `learning-reader${ending}`, letters: `learning-letters${ending}` };
}

// The files of the recogniser are kept under another name: each kind removes what is not in its own list.
export async function openFiles(folder) {
  if (typeof DecompressionStream === "undefined") throw new FileProblem("browser_too_old");
  const files = new EngineFiles(folder);
  try {
    files.cache = await caches.open(KEPT);
  } catch { // private windows of some browsers
    files.cache = null;
    files.isKept = false;
  }
  files.manifest = await files.readManifest();
  return files;
}

// The languages whose handwriting can be learned. Arabic is always offered: whoever tries it is told what is missing.
export async function learnable(folder) {
  try {
    const files = await openFiles(folder);
    return LANGUAGES.filter((language) => language === "ar" || Object.values(readerFiles(language)).every((name) => files.has(name)));
  } catch {
    return ["ar"];
  }
}
