// The settled text of one clip for each list of expected phrases: `node expected.mjs LANGUAGE clip.wav < lists.json`
import { readFileSync } from "node:fs";
import { TinyEngine } from "../../web/engine/tinyasr.js";
import { clip, file, pack } from "./node_files.mjs";
import { play } from "./play.mjs";

const [language, path] = process.argv.slice(2);
const engine = await TinyEngine.load(new WebAssembly.Module(file("engine-relaxed")), pack(language), file("voice"));
const texts = JSON.parse(readFileSync(0)).map((expected) => play(engine, language, clip(path), 1, undefined, { expected }).settled.join(" "));
console.log(JSON.stringify(texts));
