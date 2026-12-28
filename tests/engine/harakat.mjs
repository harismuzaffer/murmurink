// Adds harakat to sentences: `node harakat.mjs IN.json`, a list of lists of words. Prints the same form as JSON.
import { readFileSync } from "node:fs";
import { Vowels } from "../../web/engine/vowels.js";
import { file } from "./node_files.mjs";

const program = new WebAssembly.Module(file(process.argv[3] ?? "harakat-engine"));
const numbers = JSON.parse(new TextDecoder().decode(file("characters")));
const vowels = await Vowels.load(program, file(process.argv[4] ?? "harakat"), numbers);
const began = performance.now();
const marked = JSON.parse(readFileSync(process.argv[2])).map((sentence) => vowels.add(sentence));
console.error(`${Math.round(performance.now() - began)} ms for ${marked.flat().length} words`);
console.log(JSON.stringify(marked));
