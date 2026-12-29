// Speech, harakat and learning by the native engine of the Android app, for the page: the same four functions as for the
// browser's own engine, agreed in docs/ANDROID.md. The app gives the page the object `khattNative`; android/engine/ is
// behind it.
//
// Which words are shown, when they settle, how often is read again and where harakat go is decided by the same JavaScript
// as in the browser. The native side only computes. So these rules exist once, and one test covers both.
import { BrowserEngine } from "./browser-engine.js";
import { appBridge } from "./native-bridge.js";
import { NativeHarakat } from "./native-harakat.js";
import { learnNatively } from "./native-learning.js";
import { NativeSpeech } from "./native-speech.js";

let known = null; // a promise of the abilities
let harakat = null; // the model is loaded when it is first needed

// { languages, harakat, notice, learning }
export function abilities() {
  known ??= appBridge().ask("abilities").catch((error) => {
    known = null;
    throw error;
  });
  return known;
}

export function loadEngine({ language, onProgress } = {}) {
  return NativeEngine.load({ language, onProgress });
}

export function addHarakat(words) {
  harakat ??= new NativeHarakat(appBridge());
  return harakat.add(words);
}

export function learnHandwriting(pages, options) {
  return learnNatively(appBridge(), pages, options);
}

// As BrowserEngine, with the native recogniser in the place of its worker.
export class NativeEngine extends BrowserEngine {
  // Nothing is downloaded, so onProgress(done, total) is called once at the end. Rejects with a Problem.
  static async load({ language, onProgress, bridge = appBridge() }) {
    const { languages } = await bridge.ask("abilities");
    const { ms, memory } = await bridge.ask("load", { language });
    const engine = new NativeEngine();
    engine.patience = 30; // seconds, as on the server: a phone that is busy for a moment catches up, and no sound is lost meanwhile
    engine.language = language;
    engine.languages = languages;
    engine.loadTime = ms;
    engine.memory = memory;
    engine.speech = new NativeSpeech(bridge);
    onProgress?.(1, 1);
    return engine;
  }

  // As in BrowserEngine, but words come only through onTranscript. The start message may also have `notice`, to follow the
  // speaker into other languages, and `others`: what is expected in each of them.
  connect(options) {
    const socket = super.connect(options);
    const [start, answer] = [socket.start.bind(socket), socket.answer.bind(socket)];
    socket.start = (order) => {
      const others = this.languages.filter((one) => one !== order.language).map((one) => [one, order.others?.[one] ?? []]);
      this.speech.others = order.notice && others.length ? Object.fromEntries(others) : null;
      start(order);
    };
    socket.answer = (message) => message.type !== "text" && answer(message);
    return socket;
  }
}
