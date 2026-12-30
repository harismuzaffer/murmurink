// The learning program: browser/learning/src/lib.rs, compiled to WebAssembly.
import { chooseProgram as chooseEngine } from "../abilities.js";
import { Helpers } from "./threads.js";

const PAGE = 65536; // bytes
const [FIRST_MEMORY, MOST_MEMORY] = [64 * 1024 * 1024, 1024 * 1024 * 1024]; // as browser/learning/build.py tells the linker
const PIECE = 1024 * 1024; // bytes of a file that are copied at once
const [PROBLEM, PROFILE, PLACES, INK] = [0, 1, 2, 3]; // numbers of learning_result

// Which version of the program this browser gets, and how many helpers: by the same rules as for the recogniser.
export function chooseProgram(threads) {
  const { name, simple = name, helpers } = chooseEngine(threads);
  const mine = (engine) => engine.replace("engine", "learning");
  return { name: mine(simple), shared: mine(name), helpers };
}

export class LearningProgram {
  // `files` holds Blobs: program, and sharedProgram if there are helpers.
  static async start(files, helpers, onProgress) {
    const program = new LearningProgram();
    if (!(helpers > 0 && await program.shareWork(files.sharedProgram, helpers, onProgress))) {
      const env = { progress: onProgress };
      const { instance } = await WebAssembly.instantiate(await files.program.arrayBuffer(), { env });
      program.exports = instance.exports;
      program.memory = instance.exports.memory;
    }
    program.session = program.exports.learning_new();
    return program;
  }

  // Several threads. False if they do not start: one thread gives the same result, only later.
  async shareWork(file, count, onProgress) {
    const helpers = new Helpers(count);
    try {
      const program = await WebAssembly.compile(await file.arrayBuffer());
      this.memory = new WebAssembly.Memory({ initial: FIRST_MEMORY / PAGE, maximum: MOST_MEMORY / PAGE, shared: true });
      const env = { memory: this.memory, progress: onProgress, share_out: (shares, job) => helpers.shareOut(shares, job) };
      this.exports = (await WebAssembly.instantiate(program, { env })).exports;
      const newWorker = () => new Worker(new URL("./helper.js", import.meta.url), { type: "module" });
      await helpers.start(program, this.memory, this.exports, newWorker);
      this.helpers = count;
      return true;
    } catch (error) {
      console.warn("Learning goes on with one thread", error);
      helpers.stop();
      return false;
    }
  }

  // The readers, once the photos are unpacked: both together would take more memory than some phones give. The first one is
  // for the pages; a second one if the hand shall write another language.
  async loadReaders({ readers, font }) {
    const { exports, session } = this;
    const isRight = (fits) => {
      if (!fits) throw new Error("The files of the reader do not fit the learning program");
    };
    for (const { language, reader, letters } of readers) {
      const [weights, names] = [await this.copy(reader), await this.copy(letters)];
      // The program goes on using the weights where they are.
      isRight(this.withBytes(new TextEncoder().encode(language), (name) =>
        exports.learning_reader(session, name, weights, reader.size / 2, names, letters.size)));
      exports.khatt_free(names, letters.size);
    }
    const shapes = await this.copy(font);
    isRight(exports.learning_font(session, shapes, font.size / 2));
    exports.khatt_free(shapes, font.size);
  }

  // Copies a file into the program's memory piece by piece, so that it is never there twice.
  async copy(blob) {
    const start = this.exports.khatt_alloc(blob.size);
    let done = 0;
    for await (const piece of piecesOf(blob)) {
      this.bytes(start + done, piece.length).set(piece);
      done += piece.length;
    }
    return start;
  }

  // Looked up each time, because the memory may have grown.
  bytes(start, size) {
    return new Uint8Array(this.memory.buffer, start, size);
  }

  // The pages wait until readPage takes them, the first one first.
  beginPage(height, width) {
    this.width = width;
    this.exports.learning_page(this.session, height, width);
  }

  addRows(grey) {
    this.withBytes(grey, (start) => this.exports.learning_rows(this.session, start, grey.length, this.width));
  }

  // Reads the next page. Returns the code of a problem, or "".
  readPage(text) {
    const written = new TextEncoder().encode(text);
    const isFine = this.withBytes(written, (start) => this.exports.learning_read(this.session, start, written.length));
    return isFine ? "" : this.problem();
  }

  withBytes(bytes, use) {
    const start = this.exports.khatt_alloc(bytes.length);
    this.bytes(start, bytes.length).set(bytes);
    const result = use(start);
    this.exports.khatt_free(start, bytes.length);
    return result;
  }

  // Makes the hand of all pages. Returns the code of a problem, or "".
  finish() {
    return this.exports.learning_finish(this.session) ? "" : this.problem();
  }

  problem() {
    return new TextDecoder().decode(this.result(PROBLEM));
  }

  // What was learned: the bytes of profile.json, and the pictures as writeInk takes them.
  learned() {
    return { profile: this.result(PROFILE), places: new Uint32Array(this.result(PLACES).buffer), ink: this.result(INK) };
  }

  // A copy, because most functions of the browser refuse shared memory.
  result(which) {
    const start = this.exports.learning_result(this.session, which) >>> 0;
    return new Uint8Array(this.bytes(start, this.exports.learning_result_size(this.session, which)));
  }
}

// The content of a file in pieces, each valid until the next one. Where the browser can, all of them use the same buffer:
// others would wait for the garbage collector and take as much memory as the file.
async function* piecesOf(blob) {
  let reader;
  try {
    reader = blob.stream().getReader({ mode: "byob" });
  } catch { // older browsers
    for (let done = 0; done < blob.size; done += PIECE) {
      yield new Uint8Array(await blob.slice(done, done + PIECE).arrayBuffer());
    }
    return;
  }
  let buffer = new ArrayBuffer(PIECE);
  for (;;) {
    const { value, done } = await reader.read(new Uint8Array(buffer));
    if (done) return;
    yield value;
    buffer = value.buffer;
  }
}
