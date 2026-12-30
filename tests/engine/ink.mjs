// Draws words in Node as the ink worker does in a browser.
//   ink.mjs draw <folder>      stdin [[word, seed], …]   -> [{ width, height, baseline, advance, ink } or null, …]
//   ink.mjs shapes             stdin [[function, …arguments], …]
//   ink.mjs numbers            stdin [[text, …], [percentile, …]]
//   ink.mjs characters         -> what the text helpers say about every character
import { readFileSync } from "node:fs";
import { gunzipSync } from "node:zlib";
import { BaseLetters } from "../../web/engine/ink/base-letters.js";
import { EnglishWriter } from "../../web/engine/ink/english.js";
import { clean, cleanEnglish, isAlnum, isWritable, orderOnPaper } from "../../web/engine/ink/letters.js";
import * as shapes from "../../web/engine/ink/shapes.js";
import { Writer } from "../../web/engine/ink/writer.js";
import { toPng } from "../../web/engine/ink/png.js";
import { PythonRandom, crc32, hasSpace, percentile, tidy } from "../../web/engine/like-python.js";
import { readProfile } from "../../web/engine/store/profile.js";

const given = () => JSON.parse(readFileSync(0, "utf8"));
const base64 = (data) => Buffer.from(data.buffer, data.byteOffset, data.byteLength).toString("base64");
const font = new BaseLetters(JSON.parse(gunzipSync(readFileSync(new URL("../../web/engine/data/letters.bin", import.meta.url)))));

const modes = {
  async draw(folder) {
    const profile = await readProfile(readFileSync(`${folder}/profile.json`), readFileSync(`${folder}/ink.npz`));
    const writer = new (profile.language === "en" ? EnglishWriter : Writer)(profile, font);
    const answers = [];
    for (const [word, seed] of given()) {
      const drawn = writer.draw(word, seed);
      answers.push(drawn && {
        width: drawn.ink.width, height: drawn.ink.height, baseline: drawn.baseline, advance: drawn.advance,
        png: Buffer.from(await (await toPng(drawn.ink, writer.hand.darkness)).arrayBuffer()).toString("base64"),
      });
    }
    return answers;
  },

  shapes: () => given().map(([name, width, height, pixels, ...rest]) => {
    const bytes = Uint8Array.from(Buffer.from(pixels, "base64"));
    if (name === "widened") return base64(shapes.widened(bytes, width, height, ...rest));
    if (name === "pieces") return shapes.pieces(bytes, width, height);
    if (name === "lean") return base64(shapes.lean(new shapes.Shape(width, height, new Float32Array(bytes.buffer)), ...rest).data);
    const picture = new shapes.Shape(width, height, bytes);
    const result = shapes[name](picture, ...rest); // thickLine and disc draw on the picture itself
    return base64((result ?? picture).data);
  }),

  numbers() {
    const [texts, lists] = given();
    return [texts.map((text) => {
      const chance = new PythonRandom(crc32(text));
      const numbers = Array.from({ length: 700 }, () => chance.random());
      return [...numbers.slice(-3), new PythonRandom(crc32(text)).gauss(1, 3)];
    }), lists.map(([values, percent]) => percentile(values, percent))];
  },

  characters() {
    const found = { space: [], alnum: [], writable: [], writableInUrdu: [], writableInEnglish: [], unseen: [], leftToRight: [], cleaned: [], cleanedInUrdu: [], cleanedInEnglish: [] };
    for (let code = 0; code < 0x110000; code++) {
      if (code >= 0xd800 && code < 0xe000) continue;
      const c = String.fromCodePoint(code);
      if (hasSpace(c)) found.space.push(code);
      if (isAlnum(c)) found.alnum.push(code);
      if (isWritable(c)) found.writable.push(code);
      if (isWritable(c, "ur")) found.writableInUrdu.push(code);
      if (isWritable(c, "en")) found.writableInEnglish.push(code);
      if (tidy(`a${c}b`) === "ab") found.unseen.push(code);
      if (!/\p{L}/u.test(c) && orderOnPaper([c, c], font.runsLeftToRight)[0] === 1) found.leftToRight.push(code);
      if (clean(c) !== c) found.cleaned.push([code, clean(c)]);
      if (clean(c, "ur") !== c) found.cleanedInUrdu.push([code, clean(c, "ur")]);
      if (cleanEnglish(c) !== c) found.cleanedInEnglish.push([code, cleanEnglish(c)]);
    }
    return found;
  },
};

const [mode, ...rest] = process.argv.slice(2);
console.log(JSON.stringify(await modes[mode](...rest)));
