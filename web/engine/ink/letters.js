// Facts about Arabic and Urdu writing. A port of the part of khatt/handwriting/letters.py that drawing needs, and of is_writable
// in khatt/server/inker.py; tests/engine/test_ink.py compares them: change both together.

const NON_JOINING = new Set("اأإآٱدذرزوؤةىءڈڑژںےۓۂۃ"); // letters that never connect to the letter after them
const ALEFS = new Set("اأإآٱ");
// By the language that a hand writes. One for English has its own way of drawing, so its letters will not come here.
const LETTERS = {
  ar: new Set("ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىيٱ"),
  ur: new Set("ءآأؤئابپتٹثجچحخدڈذرڑزژسشصضطظعغفقکگلمنںوہۂۃھیےۓ"),
};
// Text in Urdu is often typed with the Arabic characters, which look the same or almost the same.
const TYPED_IN_URDU = new Map([..."كيىهةإٱ"].map((c, i) => [c, "کییہۃاا"[i]]));
// An opening bracket is the right-hand one in Arabic, so its shape is mirrored.
const MIRRORED = new Map([..."()[]{}«»<>"].map((sign, i) => [sign, ")(][}{»«><"[i]]));
const DOTS_ABOVE = new Set("تثنخذزشضظغفقةأؤئآٹڈڑژۓۂۃ"); // or a hamza or a small tah
const DOTS_BELOW = new Set("بيجإپچ");
const DOTS_BELOW_JOINED = new Set("یہ"); // only where the next letter joins; the second has a hook

const [FARSI_KAF, FARSI_YA, TATWEEL] = "کیـ";
const NOT_DRAWN = /[\p{Mn}\p{Cf}ـ]/gu; // vowel signs and other marks
const NOT_LETTERS = /[\P{L}ـ]/gu;
const DIGIT = /\p{Nd}/u;
const IS_LETTER_OR_NUMBER = /^[\p{L}\p{N}]/u;

export const isAlnum = (text) => IS_LETTER_OR_NUMBER.test(text);

const known = new Map();

// One drawn letter: { text, joinedRight, joinedLeft, key, side }. The same letter in the same form is always the same
// object. `side` is where its dots or hamza are: "above", "below" or null. Lam-alef is one letter.
export function letter(text, joinedRight, joinedLeft) {
  const key = `${text}|${Number(joinedRight)}|${Number(joinedLeft)}`;
  let found = known.get(key);
  if (!found) {
    const last = Array.from(text).at(-1);
    const isBelow = DOTS_BELOW.has(last) || (joinedLeft && DOTS_BELOW_JOINED.has(text));
    const side = DOTS_ABOVE.has(last) ? "above" : isBelow ? "below" : null;
    found = Object.freeze({ text, joinedRight, joinedLeft, key, side });
    if (known.size < 2000) known.set(key, found); // a word may hold any sign of Unicode; the key alone decides
  }
  return found;
}

// Whether a handwriting for this language has all letters of a word. One for Arabic cannot write English and most Urdu
// words; one for Urdu can write most Arabic words.
export function isWritable(word, language = "ar") {
  const letters = Array.from(word.normalize("NFKC").replace(NOT_LETTERS, ""));
  if (language === "ur") return Array.from(clean(letters.join(""), "ur")).every((c) => LETTERS.ur.has(c));
  if (letters.at(-1) === FARSI_YA) return false;
  return letters.every((c) => LETTERS.ar.has(c) || c === FARSI_KAF || c === FARSI_YA);
}

// Without vowel signs and tatweel, which are not drawn, and with ligature characters unfolded.
export function clean(text, language = "ar") {
  const unfolded = text.normalize("NFKC");
  if (language === "ur") return unfolded.replace(/[كيىهةإٱ]/g, (c) => TYPED_IN_URDU.get(c)).replace(NOT_DRAWN, "");
  // Farsi ya and kaf look the same in the forms that are drawn.
  return unfolded.replaceAll(FARSI_YA, "ي").replaceAll(FARSI_KAF, "ك").replace(NOT_DRAWN, "");
}

// The connected groups of letters of a word, each a list of letters. Takes a list of characters.
export function splitGroups(characters, language = "ar") {
  const known = LETTERS[language];
  const groups = [];
  let group = [];
  const end = () => {
    if (group.length) groups.push(group);
    group = [];
  };
  for (const token of splitTokens(characters)) {
    const first = token[0];
    if (!known.has(first) || token === "ء") {
      end();
      groups.push([token]);
      continue;
    }
    group.push(token);
    if (NON_JOINING.has(token.at(-1))) end();
  }
  end();
  return groups.map((tokens) => tokens.map((token, i) => letter(token, i > 0, i < tokens.length - 1)));
}

// Characters, with lam-alef kept together.
function splitTokens(characters) {
  const tokens = [];
  for (const c of characters) {
    if (tokens.at(-1) === "ل" && ALEFS.has(c)) tokens[tokens.length - 1] += c;
    else tokens.push(c);
  }
  return tokens;
}

// The place in the text of each character, from the right edge of the word to the left. Numbers run left to right
// inside Arabic text, so their order is reversed. `runsLeftToRight` comes from BaseLetters.
export function orderOnPaper(characters, runsLeftToRight) {
  const order = [];
  for (let i = 0, end; i < characters.length; i = end) {
    end = i + 1;
    if (runsLeftToRight(characters[i])) {
      while (end < characters.length && (runsLeftToRight(characters[end]) || isInsideNumber(characters, end))) end++;
    }
    for (let place = end - 1; place >= i; place--) order.push(place);
  }
  return order;
}

// A decimal point or a colon between two digits belongs to the number.
function isInsideNumber(characters, i) {
  return ".,:/٫٬".includes(characters[i]) && DIGIT.test(characters[i - 1]) && DIGIT.test(characters[i + 1] ?? "");
}

// Characters of a word in the order they are placed, right to left.
export function asDrawn(characters, runsLeftToRight) {
  return orderOnPaper(characters, runsLeftToRight).map((i) => MIRRORED.get(characters[i]) ?? characters[i]);
}
