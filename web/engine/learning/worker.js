// Learns one handwriting; see learn.js, which starts this worker and ends it.
import { Problem } from "../../problem.js";
import { EngineFiles, FileProblem } from "../files.js";
import { writeInk } from "./npz.js";
import { checkPicture } from "./picture.js";
import { LearningProgram, chooseProgram } from "./program.js";

// Shares of the progress bar, as in khatt/handwriting/learning.py.
const [READY, READ] = [0.02, 0.3];
const KEPT = "khatt-learning"; // name of the browser's cache

self.onmessage = async ({ data }) => {
  try {
    const learned = await learn(data);
    self.postMessage(learned, [learned.profile.buffer, learned.ink.buffer]);
  } catch (error) {
    if (!(error instanceof Problem)) console.error("Learning a handwriting failed", error);
    self.postMessage({ problem: describe(error) });
  }
};

async function learn({ pages, folder, threads }) {
  for (const [i, { file }] of pages.entries()) await checkPicture(file, i + 1);
  const files = await load(folder, threads);
  let [from, to] = [READY, READ]; // of the progress bar, for the present step
  const program = await LearningProgram.start(files, files.helpers, (done) => report(from + (to - from) * done));
  for (const [i, { file }] of pages.entries()) await unpack(file, i + 1, program);
  await program.loadReader(files);
  report(READY);
  for (const [i, { text }] of pages.entries()) {
    [from, to] = [i, i + 1].map((count) => READY + (READ - READY) * count / pages.length);
    stopAt(program.readPage(text), i + 1);
    report(to);
  }
  [from, to] = [READ, 1];
  stopAt(program.finish());
  const { profile, places, ink } = program.learned();
  report(1);
  return {
    profile, ink: await writeInk(places, ink),
    helpers: program.helpers ?? 0, memory: program.memory.buffer.byteLength, // for the test page
  };
}

// Gives the program the grey rows of a photo.
async function unpack(file, page, program) {
  const worker = new Worker(new URL("./photo-worker.js", import.meta.url), { type: "module" });
  try {
    await new Promise((resolve, reject) => {
      worker.onerror = (event) => reject(new Error(event.message || "the photo worker did not start"));
      worker.onmessage = ({ data: { height, width, rows, problem } }) => {
        if (height) program.beginPage(height, width);
        else if (rows) program.addRows(rows);
        else if (problem) reject(new Problem(problem.code, problem));
        else resolve();
      };
      worker.postMessage({ file, page });
    });
  } finally {
    worker.terminate();
  }
}

// The files as Blobs, which may stay on the disk until they are needed.
async function load(folder, threads) {
  const { name, shared, helpers } = chooseProgram(threads);
  const files = await openFiles(folder);
  const names = [name, ...(helpers > 0 ? [shared] : []), "learning-reader", "learning-letters", "learning-font"];
  if (!names.every((one) => files.has(one))) throw new Problem("reader_missing");
  const blobs = await files.load(names, (done, total) => self.postMessage({ download: [done, total] }));
  return {
    program: blobs[name], sharedProgram: blobs[shared], reader: blobs["learning-reader"],
    letters: blobs["learning-letters"], font: blobs["learning-font"], helpers,
  };
}

// The files of the recogniser are kept under another name: each kind removes what is not in its own list.
async function openFiles(folder) {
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

const report = (progress) => self.postMessage({ progress });

function stopAt(code, page = null) {
  if (code) throw new Problem(code, { page });
}

function describe(error) {
  if (error instanceof Problem || error instanceof FileProblem) return { code: error.code, page: error.page, message: error.message };
  return { code: "learning_failed", message: String(error?.message ?? error) };
}
