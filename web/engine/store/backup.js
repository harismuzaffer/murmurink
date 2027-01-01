// A handwriting as one file, to keep it safe or to take it to another device. It is a ZIP with the same three files that
// the server has in data/handwritings/<id>/: meta.json, profile.json and ink.npz.
//
// "Save everything" gives one ZIP with all of it: meta.json, words.json, and for each handwriting a folder 1/, 2/… with those
// three files. murmurink/server/backup.py writes both kinds too.
//
// A file that is brought back may come from anybody. It is only taken if it is small enough, has exactly these parts, and
// both readProfile() and a few drawn words find nothing wrong.
import { backupName } from "../../save-file.js";
import { cleanName, cleanWords } from "./saved.js";
import { problem } from "./problems.js";
import { LARGEST_INK, LARGEST_PROFILE } from "./profile.js";
import { readZip, writeZip } from "./zip.js";

const FORMAT = "khatt-handwriting";
const EVERYTHING = "khatt-everything";
const VERSION = 1;
const LARGEST_META = 10_000;
const LARGEST = LARGEST_INK + LARGEST_PROFILE + LARGEST_META;
const MOST_PAGES = 1000;
const A_DAY = 24 * 60 * 60;
// The most in one file; murmurink/server/backup.py has the same numbers, so that whatever is saved can be opened.
const MOST_HANDS = 100;
const LARGEST_WORDS = 2 * 1024 * 1024; // 500 words with ten misspellings each, all of the greatest length, are half of it
const LARGEST_OF_ALL = 200 * 1024 * 1024; // a learned handwriting has 1 to 3 MB
const PARTS = ["meta.json", "profile.json", "ink.npz"];

const asJson = (value) => new TextEncoder().encode(JSON.stringify(value));

// One without a language is Arabic, as in profile.json.
function partsOf({ name, created, pages, language = "ar" }, { profile, ink }) {
  const meta = { format: FORMAT, version: VERSION, name, created, pages, ...(language !== "ar" && { language }) };
  return { "meta.json": asJson(meta), "profile.json": profile, "ink.npz": ink };
}

// Returns { file, name }: a Blob and a good name for it.
export function pack(handwriting, files) {
  return { file: writeZip(partsOf(handwriting, files)), name: backupName(handwriting.name) };
}

// The same with everything. `handwritings`: [{ name, created, pages, language, profile, ink }]
export function packAll(handwritings, words) {
  const files = { "meta.json": asJson({ format: EVERYTHING, version: VERSION }), "words.json": asJson({ words }) };
  handwritings.forEach((one, i) => {
    for (const [name, content] of Object.entries(partsOf(one, one))) files[`${i + 1}/${name}`] = content;
  });
  const file = writeZip(files);
  if (handwritings.length > MOST_HANDS || file.size > LARGEST_OF_ALL) throw problem("too_much_to_save");
  return file;
}

// What a file of either kind holds: { handwritings: [{ name, created, pages, profile, ink }], words, isEverything }, or a
// Problem. The caller checks the handwritings themselves, which also tells their languages.
export async function unpack(file) {
  if (file.size > LARGEST_OF_ALL) throw problem("backup_too_big");
  try {
    const bytes = new Uint8Array(await file.arrayBuffer());
    const parts = await readZip(bytes, { most: 2 + MOST_HANDS * PARTS.length, largest: LARGEST_OF_ALL, largestPart: LARGEST });
    const meta = readJson(parts, "meta.json", LARGEST_META);
    if (meta?.format !== EVERYTHING) {
      if (parts.size !== PARTS.length) throw new Error(`the file holds ${parts.size} parts`);
      return { handwritings: [readHandwriting(parts, "")], words: [], isEverything: false };
    }
    checkVersion(meta);
    const words = cleanWords(readJson(parts, "words.json", LARGEST_WORDS)?.words);
    const hands = (parts.size - 2) / PARTS.length;
    const handwritings = Array.from({ length: Math.ceil(hands) }, (_, i) => readHandwriting(parts, `${i + 1}/`));
    return { handwritings, words, isEverything: true };
  } catch (error) {
    throw problem("bad_backup", error);
  }
}

function readHandwriting(parts, folder) {
  const [profile, ink] = PARTS.slice(1).map((name) => partOf(parts, folder + name));
  if (profile.length + ink.length > LARGEST) throw new Error("a handwriting is too large");
  return { ...readMeta(readJson(parts, `${folder}meta.json`, LARGEST_META)), profile, ink };
}

function partOf(parts, name) {
  if (!parts.has(name)) throw new Error(`${name} is missing`);
  return parts.get(name);
}

function readJson(parts, name, largest) {
  const content = partOf(parts, name);
  if (content.length > largest) throw new Error(`${name} is too large`);
  return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(content));
}

function checkVersion({ version }) {
  if (version !== VERSION) throw new Error(`version ${version} is not known`);
}

function readMeta(meta) {
  if (meta?.format !== FORMAT) throw new Error("this is another kind of file");
  checkVersion(meta);
  const { created, pages } = meta;
  if (!Number.isInteger(pages) || pages < 0 || pages > MOST_PAGES) throw new Error("the number of pages is impossible");
  if (typeof created !== "number" || created < 0 || created > Date.now() / 1000 + A_DAY) throw new Error("the date is impossible");
  return { name: cleanName(meta.name), created, pages };
}
