// Questions to a worker and its answers. The page side: const { ask, close } = callWorker(address). The worker side:
// answerCalls({ name(argument) { … } }). A Problem that a method throws arrives at the caller as a Problem.
import { Problem } from "../problem.js";

// `address` is the URL of a module. A worker that breaks down is started again with the next question.
export function callWorker(address) {
  const waiting = new Map(); // by number: the ends of the promises
  let [worker, number] = [null, 0];

  const stop = (reason) => {
    worker?.terminate();
    worker = null;
    for (const { reject } of waiting.values()) reject(new Error(reason));
    waiting.clear();
  };
  const start = () => {
    const mine = new Worker(address, { type: "module" });
    mine.onmessage = ({ data: { id, result, code, reason } }) => {
      const call = waiting.get(id);
      waiting.delete(id);
      if (code) call?.reject(new Problem(code, { message: reason }));
      else if (reason !== undefined) call?.reject(new Error(reason));
      else call?.resolve(result);
    };
    mine.onerror = (event) => mine === worker && stop(event.message || "the worker did not start");
    return mine;
  };

  return {
    // `transfer` lists what the worker takes over, such as a port.
    ask(method, argument, transfer = []) {
      worker ??= start();
      return new Promise((resolve, reject) => {
        waiting.set(++number, { resolve, reject });
        worker.postMessage({ id: number, method, argument }, transfer);
      });
    },
    close: () => stop("closed"),
  };
}

export function answerCalls(methods) {
  self.onmessage = async ({ data: { id, method, argument } }) => {
    try {
      self.postMessage({ id, result: await methods[method](argument) });
    } catch (error) {
      if (!(error instanceof Problem)) console.error(error);
      self.postMessage({ id, code: error instanceof Problem ? error.code : undefined, reason: String(error.message ?? error) });
    }
  };
}
