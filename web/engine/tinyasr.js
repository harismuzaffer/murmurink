// TinyASR in WebAssembly: the same recogniser as on the server (khatt/speech/tinyasr.py), called through the
// same C interface. Runs in a worker, because reading a sentence keeps the thread busy.

const ERROR_LENGTH = 512;
const DEFAULT_BEAM = 0;
const EXPECTED_BONUS = 1.25; // as in khatt/speech/tinyasr.py; the measurements are in docs/tickets/S3.md

export class EngineError extends Error {}

const secondsNow = () => performance.now() / 1000;
const startHelper = () => new Worker(new URL("./helper.js", import.meta.url), { type: "module" });

export class TinyEngine {
  // `program` is a WebAssembly.Module, `voice` the bytes of silero_vad.onnx, and `pack` the language pack as
  // { size, read(offset, size) -> Uint8Array }: it is read in pieces, so that it is never in memory twice.
  // `threads` (threads.js, or null) needs the program that was built for it.
  // `clock` gives seconds; only tests replace it.
  static async load(program, pack, voice, { threads = null, startWorker = startHelper, clock = secondsNow } = {}) {
    const engine = new TinyEngine();
    let readError = null;
    const { exports } = await WebAssembly.instantiate(program, {
      env: {
        memory: threads?.memory, // the program for one thread brings its own
        share_out: (count, task, context) => threads.shareOut(count, task, context),
        now: clock,
        pack_size: () => pack.size,
        read_pack: (offset, target, size) => {
          try {
            engine.bytes(target >>> 0, size).set(pack.read(offset >>> 0, size));
            return 1;
          } catch (error) { // an exception must not cross WebAssembly: it would leave its memory in disorder
            readError = error;
            return 0;
          }
        },
      },
    });
    engine.exports = exports;
    engine.memory = threads?.memory ?? exports.memory;
    await threads?.start(program, exports, startWorker);
    const copy = engine.put(voice);
    engine.models = exports.khatt_load(copy, voice.length);
    exports.khatt_free(copy, voice.length);
    if (!engine.models) throw new EngineError(engine.text(exports.khatt_error()), { cause: readError });
    if (threads) exports.tinyasr_set_parallel_for(engine.models, exports.khatt_parallel_for(), 0, threads.count + 1);
    return engine;
  }

  // Start a recording. `expected` is a list of phrases that are likely to be said, `pace` is one of pace.js.
  // Its `free` must be called at the end: WebAssembly memory is not tidied up by itself.
  open(language, { expected = [], pace = null } = {}) {
    const session = new Session(this, language);
    if (pace) session.setPace(pace);
    if (expected.length) session.expect(expected);
    return session;
  }

  get memorySize() {
    return this.memory.buffer.byteLength;
  }

  // Memory can move when it grows, so views are made anew for each use.
  bytes(address, size) {
    return new Uint8Array(this.memory.buffer, address, size);
  }

  put(bytes) {
    const address = this.exports.khatt_alloc(bytes.length) >>> 0;
    if (!address) throw new EngineError("no memory left");
    this.bytes(address, bytes.length).set(bytes);
    return address;
  }

  text(address) {
    const all = new Uint8Array(this.memory.buffer, address >>> 0);
    return new TextDecoder().decode(all.slice(0, all.indexOf(0))); // a copy: shared memory is refused
  }
}

class Session {
  constructor(engine, language) {
    this.engine = engine;
    const { exports } = engine;
    const code = new TextEncoder().encode(`${language}\0`);
    const name = engine.put(code);
    const error = engine.put(new Uint8Array(ERROR_LENGTH));
    this.handle = exports.tinyasr_session_new(
      engine.models, name, exports.khatt_clock(), DEFAULT_BEAM, 0, error, ERROR_LENGTH);
    const reason = this.handle ? "" : engine.text(error);
    exports.khatt_free(name, code.length);
    exports.khatt_free(error, ERROR_LENGTH);
    if (!this.handle) throw new EngineError(reason);
  }

  setPace({ context, cap, refresh, rest, short, whole, turn, chunk, peek, peekStep }) {
    const maySkipStream = 0; // the first guesses are what a slow device needs most
    this.engine.exports.tinyasr_session_set_pace(
      this.handle, context, cap, refresh, rest, short, whole, turn, chunk, peek, peekStep, maySkipStream);
  }

  expect(phrases) {
    const lines = new TextEncoder().encode(`${phrases.join("\n")}\0`);
    const address = this.engine.put(lines);
    this.engine.exports.tinyasr_session_set_phrases(this.handle, address, EXPECTED_BONUS);
    this.engine.exports.khatt_free(address, lines.length);
  }

  // How often the open words have been read again so far.
  get readings() {
    return this.engine.exports.tinyasr_session_readings(this.handle);
  }

  // Float32Array of 16 kHz audio in, TinyASR's events out.
  push(samples) {
    const bytes = new Uint8Array(samples.buffer, samples.byteOffset, samples.byteLength);
    const address = this.engine.put(bytes);
    const events = this.engine.exports.tinyasr_session_push(this.handle, address, samples.length);
    this.engine.exports.khatt_free(address, bytes.length);
    return JSON.parse(this.engine.text(events)); // the text is valid until the next call
  }

  finish() {
    return JSON.parse(this.engine.text(this.engine.exports.tinyasr_session_finish(this.handle)));
  }

  free() {
    if (this.handle) this.engine.exports.tinyasr_session_free(this.handle);
    this.handle = 0;
  }
}
