// Spreads the big steps of the recogniser over several workers ("helpers") that share its memory.
//
// The browser allows shared memory only on a page with the headers Cross-Origin-Opener-Policy: same-origin and
// Cross-Origin-Embedder-Policy: require-corp. Without them, or if a helper does not start, one thread does it all.
// The way the shares are handed out follows web/index.html of TinyASR (GPL-3.0-or-later).

const PAGE = 65536; // bytes
const FIRST_MEMORY = 64 * 1024 * 1024; // both as browser/build.py tells the linker
const MOST_MEMORY = 512 * 1024 * 1024;
const STACK = 1024 * 1024;
const START_TIMEOUT = 10000; // ms
const LOOKS = 2000; // looks for news before falling asleep: the next step usually comes within microseconds

// Places in the notice board, a few numbers that all threads see.
const [STEP, COUNT, NEXT, DONE, TASK, CONTEXT] = [0, 1, 2, 3, 4, 5];

export function canShareMemory() {
  return typeof SharedArrayBuffer === "function" && globalThis.crossOriginIsolated === true;
}

export class Threads {
  constructor(helpers) {
    this.count = helpers; // besides the thread of the recogniser
    this.memory = new WebAssembly.Memory({ initial: FIRST_MEMORY / PAGE, maximum: MOST_MEMORY / PAGE, shared: true });
    this.board = new Int32Array(new SharedArrayBuffer(64));
    this.workers = [];
  }

  // `exports` are those of the recogniser's own instance of `program`.
  async start(program, exports, startWorker) {
    this.runShare = exports.khatt_run_share;
    const started = Array.from({ length: this.count }, () => {
      const worker = startWorker();
      this.workers.push(worker);
      const stack = exports.khatt_alloc(STACK) + STACK; // a stack grows downwards
      const own = exports.khatt_alloc(exports.__tls_size.value);
      return new Promise((resolve, reject) => {
        worker.onmessage = resolve;
        worker.onerror = (event) => reject(new Error(event.message || "a helper did not start"));
        worker.postMessage({ program, memory: this.memory, board: this.board, stack, own });
      });
    });
    let timer;
    const late = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("the helpers did not start in time")), START_TIMEOUT);
    });
    try {
      await Promise.race([Promise.all(started), late]);
    } finally {
      clearTimeout(timer);
    }
  }

  // Called by the recogniser for each step: every share runs once, on some thread, before this returns.
  shareOut(count, task, context) {
    const { board } = this;
    board[COUNT] = count;
    board[TASK] = task;
    board[CONTEXT] = context;
    Atomics.store(board, NEXT, 0);
    Atomics.store(board, DONE, 0);
    Atomics.add(board, STEP, 1);
    Atomics.notify(board, STEP);
    takeShares(board, this.runShare);
    // Each helper reports once per step, also when nothing was left for it: only then is `context` free again.
    for (let looks = 0; ; looks++) {
      const done = Atomics.load(board, DONE);
      if (done === this.count) return;
      if (looks > LOOKS) Atomics.wait(board, DONE, done, 1);
    }
  }

  stop() {
    this.workers.forEach((worker) => worker.terminate());
    this.workers = [];
  }
}

function takeShares(board, runShare) {
  const [count, task, context] = [board[COUNT], board[TASK], board[CONTEXT]];
  for (let share = Atomics.add(board, NEXT, 1); share < count; share = Atomics.add(board, NEXT, 1)) {
    runShare(task, context, share);
  }
}

// What a helper does, in its own worker (helper.js), until it is terminated.
export async function help({ program, memory, board, stack, own }, report) {
  const never = () => { throw new Error("a share must not be divided again"); };
  const { exports } = await WebAssembly.instantiate(program, {
    env: { memory, now: () => performance.now() / 1000, share_out: never, choose_file: never, pack_size: never, read_pack: never },
  });
  exports.__stack_pointer.value = stack;
  exports.__wasm_init_tls(own);
  let step = 0; // no step comes before all helpers have reported
  report();
  for (;;) {
    for (let looks = 0; Atomics.load(board, STEP) === step; looks++) {
      if (looks > LOOKS) Atomics.wait(board, STEP, step);
    }
    step = Atomics.load(board, STEP);
    takeShares(board, exports.khatt_run_share);
    Atomics.add(board, DONE, 1);
    Atomics.notify(board, DONE);
  }
}
