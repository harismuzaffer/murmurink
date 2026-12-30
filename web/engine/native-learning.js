// Learns a handwriting with the native engine. Photos are checked and unpacked as in the browser; their grey rows go to
// the engine, which does the rest. The interface is that of learning/learn.js.
import { Problem } from "../problem.js";
import { writeInk } from "./learning/npz.js";
import { checkPicture } from "./learning/picture.js";
import { checkText } from "./learning/text.js";

const MOST_PAGES = 5;

export async function learnNatively(bridge, pages, { language = "ar", writes = language, onProgress, signal, unpack = unpackInWorker } = {}) {
  if (!pages.length) throw new Problem("no_pages");
  if (pages.length > MOST_PAGES) throw new Problem("too_many_pages");
  const texts = pages.map(({ text = "" }, i) => checkText(text, i + 1, language));
  for (const [i, { file }] of pages.entries()) await checkPicture(file, i + 1);
  signal?.throwIfAborted();
  const end = new AbortController(); // however it ends, no more photos are unpacked
  let stop;
  const stopped = new Promise((_, reject) => {
    stop = () => {
      bridge.send({ type: "stop-learning" });
      reject(signal.reason);
    };
    signal?.addEventListener("abort", stop);
  });
  const learn = async () => {
    const learning = bridge.ask("learn", { texts, language, writes }, onProgress);
    const sending = sendPages(bridge, pages, unpack, end.signal);
    // The engine may refuse a photo long before the last one is unpacked.
    await Promise.race([learning, sending]);
    return learning;
  };
  try {
    const { profile, places, ink } = await Promise.race([learn(), stopped]);
    return { profile: new TextEncoder().encode(profile), ink: await writeInk(Uint32Array.from(places), bytesOf(ink)) };
  } catch (error) {
    if (!signal?.aborted) bridge.send({ type: "stop-learning" });
    throw OWN_CODES.has(error.code) ? new Problem("learning_failed", { message: error.message, cause: error }) : error;
  } finally {
    end.abort();
    signal?.removeEventListener("abort", stop);
  }
}

const OWN_CODES = new Set(["engine_broken", "bad_request", "stopped"]); // mistakes of ours that the page has no text for

async function sendPages(bridge, pages, unpack, signal) {
  for (const [i, { file }] of pages.entries()) {
    await unpack(file, i + 1, {
      begin: (height, width) => bridge.send({ type: "page", height, width }),
      add(rows) {
        bridge.send({ type: "rows" }); // says what the next ArrayBuffer is
        bridge.sendBytes(rows.buffer);
      },
    }, signal);
  }
  signal.throwIfAborted();
  bridge.send({ type: "read" });
}

// A worker of its own for each photo, as in learning/worker.js: ending it gives the memory of the picture back at once.
async function unpackInWorker(file, page, { begin, add }, signal) {
  const worker = new Worker(new URL("./learning/photo-worker.js", import.meta.url), { type: "module" });
  try {
    await new Promise((resolve, reject) => {
      signal.addEventListener("abort", () => reject(signal.reason), { once: true });
      worker.onerror = (event) => reject(new Error(event.message || "the photo worker did not start"));
      worker.onmessage = ({ data: { height, width, rows, problem } }) => {
        if (height) begin(height, width);
        else if (rows) add(rows);
        else if (problem) reject(new Problem(problem.code, problem));
        else resolve();
      };
      worker.postMessage({ file, page });
    });
  } finally {
    worker.terminate();
  }
}

function bytesOf(base64) {
  return Uint8Array.from(atob(base64), (character) => character.charCodeAt(0));
}
