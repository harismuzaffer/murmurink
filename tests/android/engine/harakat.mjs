// Adds harakat with the native engine: `node harakat.mjs IN.json`, a list of lists of words. Prints the same form.
import { readFileSync } from "node:fs";
import { startEngine } from "./native.mjs";

globalThis.window = { khattNative: startEngine() };
const { addHarakat } = await import("../../../web/engine/native-engine.js");
const sentences = JSON.parse(readFileSync(process.argv[2]));
await addHarakat(["كتاب"]); // loads the model
const began = performance.now();
const marked = [];
for (const sentence of sentences) marked.push(await addHarakat(sentence));
console.error(`${Math.round(performance.now() - began)} ms for ${marked.flat().length} words`);
console.log(JSON.stringify(marked));
window.khattNative.close();
