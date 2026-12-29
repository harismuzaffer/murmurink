// Lets several workers ("helpers") share the work of the learning program, in the same memory.
//
// Shared memory needs a page with the headers Cross-Origin-Opener-Policy: same-origin and
// Cross-Origin-Embedder-Policy: require-corp. Without them one thread does everything; the result is the same.

const STACK = 1024 * 1024; // bytes for each helper
const START_TIMEOUT = 10000; // ms
const LOOKS = 5000; // looks for news before falling asleep; the next piece of work usually comes at once

// Places on the board, a few numbers that all threads see.
const ROUND = 0; // goes up by one with each piece of work
const COUNT = 1; // shares of this piece of work
const JOB = 2; // what to do, a place in the memory
const NEXT = 3; // the first share that nobody has taken
const BUSY = 4; // helpers that have not finished this round

export class Helpers {
  constructor(count) {
    this.count = count;
    this.board = new Int32Array(new SharedArrayBuffer(8 * 4));
    this.workers = [];
  }

  // `exports` are those of the main thread's instance of `program`. Rejects if a helper does not start.
  async start(program, memory, exports, newWorker) {
    this.share = exports.learning_share;
    const started = [];
    for (let i = 0; i < this.count; i++) {
      const worker = newWorker();
      this.workers.push(worker);
      const stack = exports.khatt_alloc(STACK) + STACK; // a stack grows downwards
      const own = exports.khatt_alloc(exports.__tls_size.value);
      started.push(new Promise((resolve, reject) => {
        worker.onmessage = resolve;
        worker.onerror = (event) => reject(new Error(event.message || "a helper did not start"));
        worker.postMessage({ program, memory, board: this.board, stack, own });
      }));
    }
    let timer;
    const tooLate = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("the helpers did not start in time")), START_TIMEOUT);
    });
    try {
      await Promise.race([Promise.all(started), tooLate]);
    } finally {
      clearTimeout(timer);
    }
  }

  // The program calls this for each piece of work. It returns when every share is done.
  shareOut(count, job) {
    const { board } = this;
    board[COUNT] = count;
    board[JOB] = job;
    Atomics.store(board, NEXT, 0);
    Atomics.store(board, BUSY, this.count);
    Atomics.add(board, ROUND, 1);
    Atomics.notify(board, ROUND);
    takeShares(board, this.share);
    // `job` is gone after this function, so no helper may still be looking at it.
    waitWhile(board, BUSY, (busy) => busy > 0);
  }

  stop() {
    for (const worker of this.workers) worker.terminate();
    this.workers = [];
  }
}

function takeShares(board, share) {
  const [count, job] = [board[COUNT], board[JOB]];
  for (;;) {
    const number = Atomics.add(board, NEXT, 1);
    if (number >= count) return;
    share(job, number);
  }
}

function waitWhile(board, place, isToWait) {
  for (let looks = 0; ; looks++) {
    const value = Atomics.load(board, place);
    if (!isToWait(value)) return value;
    if (looks > LOOKS) Atomics.wait(board, place, value);
  }
}

// The whole life of a helper: it works until its worker is terminated.
export async function help({ program, memory, board, stack, own }, report) {
  const never = () => { throw new Error("only the first thread may do this"); };
  const env = { memory, share_out: never, progress: never };
  const { exports } = await WebAssembly.instantiate(program, { env });
  exports.__stack_pointer.value = stack;
  exports.__wasm_init_tls(own);
  let round = Atomics.load(board, ROUND); // no work is given out before all helpers have reported
  report();
  for (;;) {
    round = waitWhile(board, ROUND, (now) => now === round);
    takeShares(board, exports.learning_share);
    if (Atomics.sub(board, BUSY, 1) === 1) Atomics.notify(board, BUSY);
  }
}
