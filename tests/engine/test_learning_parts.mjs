// node test_learning_parts.mjs texts|file|ink < input: runs one part of web/engine/learning/ for the Python tests.
import { readFileSync } from "node:fs";
import { writeInk } from "../../web/engine/learning/npz.js";
import { checkPicture } from "../../web/engine/learning/picture.js";
import { checkText } from "../../web/engine/learning/text.js";

const input = readFileSync(0);
const problem = ({ code, page }) => {
  if (!code) throw new Error("not a problem for the user");
  return [code, page];
};

const parts = {
  texts: () => JSON.stringify(JSON.parse(input).map(([text, language]) => {
    try {
      return [checkText(text, 3, language)];
    } catch (error) {
      return problem(error);
    }
  })),
  file: async () => JSON.stringify(await checkPicture(new Blob([input]), 2).then(() => null, problem)),
  ink: () => {
    const { places, ink } = JSON.parse(input);
    return writeInk(Uint32Array.from(places), Uint8Array.from(ink));
  },
};
process.stdout.write(await parts[process.argv[2]]());
