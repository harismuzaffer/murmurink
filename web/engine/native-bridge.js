// Questions and answers between the page and the native engine: texts in JSON both ways, and ArrayBuffers to the engine.
// android/engine/README.md lists the messages.
import { Problem } from "../problem.js";

export class Bridge {
  // `port` has postMessage and the event "message", as the object that Android's WebView adds to the page.
  constructor(port) {
    this.port = port;
    this.calls = new Map(); // by number: { resolve, reject, onProgress }
    this.number = 0;
    this.onrecording = null; // gets the answers that belong to a recording
    port.addEventListener("message", ({ data }) => this.hear(JSON.parse(data)));
  }

  // A promise of the answer. `call` gets the number of the question before it is sent.
  ask(type, fields = {}, onProgress = null) {
    const call = ++this.number;
    return new Promise((resolve, reject) => {
      this.calls.set(call, { resolve, reject, onProgress });
      this.send({ ...fields, type, call });
    });
  }

  send(message) {
    this.port.postMessage(JSON.stringify(message));
  }

  sendBytes(buffer) {
    this.port.postMessage(buffer);
  }

  hear(answer) {
    const call = this.calls.get(answer.call);
    if (answer.type === "progress") {
      call?.onProgress?.(answer.share);
    } else if (call) {
      this.calls.delete(answer.call);
      if (answer.type === "done") call.resolve(answer.result);
      else call.reject(new Problem(answer.code, { message: answer.reason, page: answer.page }));
    } else if (answer.recording !== undefined) {
      this.onrecording?.(answer);
    } else {
      console.error("The native engine refused something", answer.code); // the reason may quote a message
    }
  }
}

let bridge = null;

// The one to the app around this page.
export function appBridge() {
  bridge ??= new Bridge(window.khattNative);
  return bridge;
}
