// Learns a handwriting from photos of pages on the device itself: the job of murmurink/server/learning.py without a server.
//
//   const learned = await learnHandwriting([{ file, text }], { folder: "/learning-files/", onProgress, onDownload, signal });
//   await khatt.addHandwriting({ name, pages: 1, ...learned });      // web/engine/device/murmurink.js
//
// `file` is a Blob, `text` what the page says, or "". Nothing leaves the device, and nothing is stored.
import { Problem } from "../../problem.js";
import { checkText } from "./text.js";

const MOST_PAGES = 5;

// Gives { profile, ink }: the bytes of profile.json and ink.npz. Rejects with a Problem that has the server's codes and the
// number of the page, or with the reason of `signal`.
//
// `language` is that of the pages. `writes` is what the hand will write, if it is another one: an Arabic page also gives a
// hand for Urdu. The languages are "ar", "ur" and "en"; a page in English gives a hand for English only.
//
// onProgress(share) goes from 0 to 1. onDownload(done, total) counts bytes, the first time only. `threads` is for tests.
export async function learnHandwriting(pages, { language = "ar", writes = language, folder = "/learning-files/", onProgress, onDownload, signal, threads } = {}) {
  if (!pages.length) throw new Problem("no_pages");
  if (pages.length > MOST_PAGES) throw new Problem("too_many_pages");
  const checked = pages.map(({ file, text = "" }, i) => ({ file, text: checkText(text, i + 1, language) }));
  signal?.throwIfAborted();
  const worker = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
  let stop;
  try {
    return await new Promise((resolve, reject) => {
      stop = () => reject(signal.reason);
      signal?.addEventListener("abort", stop);
      worker.onerror = (event) => reject(new Problem("learning_failed", { message: event.message || "The worker did not start" }));
      worker.onmessage = ({ data: { progress, download, problem, ...learned } }) => {
        if (progress !== undefined) onProgress?.(progress);
        else if (download) onDownload?.(...download);
        else if (problem) reject(new Problem(problem.code, problem));
        else resolve(learned);
      };
      worker.postMessage({ pages: checked, language, writes, folder: new URL(folder, location.href).href, threads });
    });
  } finally {
    // The only way to stop the program in the middle of a step, and the only one to get its memory back.
    worker.terminate();
    signal?.removeEventListener("abort", stop);
  }
}
