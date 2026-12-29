// The native engine for tests in Node: the program android/engine/build/khatt-engine, behind the object that the app gives
// to its page. So these tests run the JavaScript and the Rust of the app, but neither Kotlin nor a WebView.
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";

export const ROOT = new URL("../../../", import.meta.url).pathname;
const BUILT = `${ROOT}android/engine/build/`;

// `log(direction, message)` sees every text message.
export function startEngine({ models = `${BUILT}models`, threads, log = () => {} } = {}) {
  const env = { ...process.env, ...(threads && { KHATT_THREADS: String(threads) }) };
  const program = spawn(`${BUILT}khatt-engine`, [models], { stdio: ["pipe", "pipe", "inherit"], env });
  const port = new EventTarget();
  port.postMessage = (message) => {
    if (typeof message === "string") log("to", message);
    const line = typeof message === "string" ? message : `bytes ${Buffer.from(message).toString("base64")}`;
    program.stdin.write(`${line}\n`);
  };
  port.program = program;
  port.close = () => {
    program.on("exit", () => process.exit()); // the page's own channels would keep Node waiting
    program.stdin.end();
  };
  createInterface({ input: program.stdout }).on("line", (line) => {
    log("from", line);
    port.dispatchEvent(new MessageEvent("message", { data: line }));
  });
  return port;
}
