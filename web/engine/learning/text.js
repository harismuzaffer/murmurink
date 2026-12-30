// The text of a page, as khatt/server/uploads.py and khatt/handwriting/learning.py prepare it.
import { Problem } from "../../problem.js";
import { clean } from "../ink/letters.js";
import { length, split } from "../like-python.js";

const MOST_CHARACTERS = 5000;
const LINES = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/; // where Python's splitlines divides

// The text without empty lines and needless spaces. An empty text is fine: then the page is read by the app itself.
// `language` is that of the page.
export function checkText(text, page, language = "ar") {
  const tidy = text.split(LINES).map((line) => split(line).join(" ")).filter(Boolean).join("\n");
  if (length(tidy) > MOST_CHARACTERS) throw new Problem("text_too_long", { page });
  if (tidy && !/[\u0621-\u064a]/.test(tidy)) throw new Problem("no_arabic", { page });
  return tidy.split("\n").map((line) => split(clean(line, language)).join(" ")).join("\n");
}
