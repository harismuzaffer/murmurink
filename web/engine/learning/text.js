// The text of a page, as murmurink/server/uploads.py and murmurink/handwriting/learning.py prepare it.
import { Problem } from "../../problem.js";
import { clean, cleanEnglish } from "../ink/letters.js";
import { length, split } from "../like-python.js";

const MOST_CHARACTERS = 5000;
// A text needs letters of the language of its page. Without them the page gets one of these problems.
const LETTERS = {
  ar: [/[\u0621-\u064a]/, "no_arabic"],
  ur: [/[\u0621-\u064a\u0671-\u06d3]/, "text_mismatch"],
  en: [/[A-Za-z]/, "text_mismatch"],
};
const LINES = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/; // where Python's splitlines divides

// The text without empty lines and needless spaces. An empty text is fine: then the page is read by the app itself.
// `language` is that of the page.
export function checkText(text, page, language = "ar") {
  const tidy = text.split(LINES).map((line) => split(line).join(" ")).filter(Boolean).join("\n");
  if (length(tidy) > MOST_CHARACTERS) throw new Problem("text_too_long", { page });
  const [letters, problem] = LETTERS[language];
  if (tidy && !letters.test(tidy)) throw new Problem(problem, { page, language });
  const cleaned = (line) => split(language === "en" ? line.split(" ").map(cleanEnglish).join(" ") : clean(line, language));
  return tidy.split("\n").map((line) => cleaned(line).join(" ")).join("\n");
}
