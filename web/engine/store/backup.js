// A handwriting as one file, to keep it safe or to take it to another device. It is a ZIP with the same three files that
// the server has in data/handwritings/<id>/: meta.json, profile.json and ink.npz.
//
// A file that is brought back may come from anybody. It is only taken if it is small enough, has exactly these parts, and
// both readProfile() and a few drawn words find nothing wrong.
import { cleanName } from "./saved.js";
import { problem } from "./problems.js";
import { LARGEST_INK, LARGEST_PROFILE } from "./profile.js";
import { readZip, writeZip } from "./zip.js";

const FORMAT = "khatt-handwriting";
const VERSION = 1;
const LARGEST_META = 10_000;
const LARGEST = LARGEST_INK + LARGEST_PROFILE + LARGEST_META;
const MOST_PAGES = 1000;
const A_DAY = 24 * 60 * 60;
export const ENDING = ".khatt";

// Returns { file, name }: a Blob and a good name for it.
export function pack({ name, created, pages }, { profile, ink }) {
  const meta = { format: FORMAT, version: VERSION, name, created, pages };
  const file = writeZip({ "meta.json": new TextEncoder().encode(JSON.stringify(meta)), "profile.json": profile, "ink.npz": ink });
  return { file, name: (name.replace(/[\\/:*?"<>|.\s]+/g, " ").trim() || "khatt") + ENDING };
}

// The parts of a backup: { name, created, pages, profile, ink }, or a Problem. The caller checks the handwriting itself.
export async function unpack(file) {
  if (file.size > LARGEST + 10_000) throw problem("backup_too_big");
  try {
    const parts = await readZip(new Uint8Array(await file.arrayBuffer()), { most: 3, largest: LARGEST });
    const [meta, profile, ink] = ["meta.json", "profile.json", "ink.npz"].map((name) => {
      if (!parts.has(name)) throw new Error(`${name} is missing`);
      return parts.get(name);
    });
    if (meta.length > LARGEST_META) throw new Error("meta.json is too large");
    return { ...readMeta(JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(meta))), profile, ink };
  } catch (error) {
    throw problem("bad_backup", error);
  }
}

function readMeta(meta) {
  if (meta?.format !== FORMAT) throw new Error("this is another kind of file");
  if (meta.version !== VERSION) throw new Error(`version ${meta.version} is not known`);
  const { created, pages } = meta;
  if (!Number.isInteger(pages) || pages < 0 || pages > MOST_PAGES) throw new Error("the number of pages is impossible");
  if (typeof created !== "number" || created < 0 || created > Date.now() / 1000 + A_DAY) throw new Error("the date is impossible");
  return { name: cleanName(meta.name), created, pages };
}
