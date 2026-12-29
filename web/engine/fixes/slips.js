// Finds slips of the tongue: words said twice by accident, and corrections such as "on Monday, no, on Tuesday". A port of
// khatt/fixes/slips.py, where the reasons for the rules are. tests/engine/test_corrections.py compares the two, the
// word lists included: change both together.
//
// Removing a word that was meant is much worse than leaving a slip. So only a repeat that no grammar allows is sure.
import { letters } from "./letters.js";

const LONGEST_PHRASE = 6; // words
const LONGEST_CORRECTED = 4; // words that a correction may take back
const SHORTEST_CUT = 3; // letters; less than that starts too many words
const PAUSE = 0.25; // seconds; sets off a "no" that corrects from one that belongs to the sentence
const LATE_START = 5; // seconds; a list that starts later is only the last part of a recording

const END_MARKS = new Set(".؟?!۔");
const QUOTES = new Set("\"«»()“”‘[]");
const MARKS = new Set([...END_MARKS, ...QUOTES, ...",،؛;:…'’-–"]);
const HARAKAT = /[\u064e-\u0652\u0670\u0640]/g; // not tanwin: "إذاً" is another word than "إذا"

const wordsOf = (text) => new Set(text.split(/\s+/).filter(Boolean));
const markers = ({ clear = "", pause = "", pauses = "" }) => new Map(Object.entries({ clear, pause, pauses })
  .flatMap(([need, list]) => list.split(",").filter(Boolean).map((marker) => [marker.trim(), need])));

// What may and may not be said twice in one language. All words are in their plain form.
//   unfinished: a thought cannot end here, so saying it twice is always a slip
//   doubtful: twice is mostly a slip, but can be right: "what it is is a test"
//   anyWordDoubtful: the same for all other words, except `meant`, which are often doubled on purpose
//   linking: "again and again and again": a phrase that starts or ends so may be a chain
//   asking: "who are we, who are we": after these, a pronoun can end a thought
//   markers: words that announce a correction: "clear", or "pause" if they need one next to them, "pauses" on both sides
//   openers: a correction starts again at one of these: "on Monday, no, on Tuesday"
//   closers: the same for Urdu, where they follow: "پیر کو، نہیں، منگل کو"
//   kinds: one replaces another of its kind: "Monday, no, Tuesday"
export const RULES = {
  en: {
    unfinished: wordsOf(`the a an your our their its and but or because if of i we they
      i'm we're you're they're i've we've you've they've i'll we'll you'll they'll he'll she'll it'll
      i'd we'd they'd there's let's it's that's what's who's here's where's`),
    doubtful: new Set(),
    anyWordDoubtful: true,
    meant: wordsOf(`very really so too much many more most long far big little old good bad never ever no yes yeah yep
      yup okay ok right well oh ah aah ooh ha haha hey hi hello bye there now please wait stop go come run look listen
      help easy quick quickly slowly nice great fine sorry thanks sure hot cold deep high low wide small tiny
      had that her night knock blah bla la na da ta cha pom tut hip chop tick ding beep boo choo woo doo
      again etc same half fifty-fifty out up down on again's mama papa dada baby daddy mommy mummy
      zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy
      eighty ninety hundred thousand million billion trillion double triple point`),
    linking: wordsOf("and or after by to upon of on in within over for more less but step day"),
    asking: wordsOf(`am are is was were do does did can could shall should will would have has had may might must
      and or than as like not don't can't aren't won't here there where how what who whom`),
    pronouns: wordsOf("i we they"),
    markers: markers({
      pause: "no, sorry, no no",
      clear: "no wait, no sorry, i mean, i meant, no i mean, sorry i mean, i'm sorry, or rather",
    }),
    openers: wordsOf(`on in at to for from with by of the a an my your his her our their this next last about before
      after until`),
    closers: new Set(),
    kinds: [
      wordsOf("monday tuesday wednesday thursday friday saturday sunday"),
      wordsOf("january february march april may june july august september october november december"),
      wordsOf("yesterday today tonight tomorrow"),
    ],
  },
  ar: {
    unfinished: wordsOf(`في على إلى الى عن أن التي الذي الذين اللي اللى لأن لقد ثم لكن ولكن إذا اذا عند هل أو لن قد
      عشان علشان لما`),
    doubtful: wordsOf("من مع إن ان كان كانت هذا هذه أنا انا نحن كل بعض كما حتى يعني احنا إحنا ده دي زي"),
    anyWordDoubtful: false,
    meant: new Set(),
    linking: wordsOf("ثم أو لكن ولكن بعد"),
    asking: new Set(),
    pronouns: new Set(),
    markers: markers({
      pauses: "لا, لا لا",
      pause: "آسف, اسف",
      clear: "أقصد, اقصد, قصدي, أعني, اعني, عفوا, عفواً, عذرا, عذراً, لا أقصد, لا اقصد, لا قصدي, لا عفوا, لا آسف, أو بالأحرى",
    }),
    openers: wordsOf("في على إلى الى من عن مع يوم شهر سنة عام الساعة قبل بعد هذا هذه"),
    closers: new Set(),
    kinds: [
      wordsOf("الاثنين الإثنين الثلاثاء الأربعاء الاربعاء الخميس الجمعة السبت الأحد الاحد"),
      wordsOf("يناير فبراير مارس أبريل ابريل مايو يونيو يوليو أغسطس اغسطس سبتمبر أكتوبر اكتوبر نوفمبر ديسمبر"),
      wordsOf("أمس امس اليوم غدا غداً"),
    ],
  },
  ur: {
    unfinished: wordsOf("کہ نے اور لیکن مگر اگر یا کیونکہ مجھے چونکہ تاکہ"),
    doubtful: wordsOf("کو کا کے کی سے پر یہ وہ اس ان ہم آپ اب پھر میرے میرا میری ہے ہیں مطلب یعنی"),
    anyWordDoubtful: false,
    meant: new Set(),
    linking: wordsOf("اور یا لیکن مگر سے"),
    asking: new Set(),
    pronouns: new Set(),
    markers: markers({
      pauses: "نہیں, نہیں نہیں",
      clear: `میرا مطلب, میرا مطلب ہے, نہیں میرا مطلب, نہیں میرا مطلب ہے, سوری, معاف کیجیے, معاف کیجئے, معاف کیجیے گا,
        معاف کیجئے گا, معذرت`,
    }),
    openers: new Set(),
    closers: wordsOf("کو میں سے پر کا کے کی نے تک بجے"),
    kinds: [
      wordsOf("پیر سوموار منگل بدھ جمعرات جمعہ ہفتہ ہفتے اتوار"),
      wordsOf("جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر"),
    ],
  },
};

const WORSHIP = wordsOf(`god lord allah jesus christ amen hallelujah alleluia holy glory praise pray subhanallah
  alhamdulillah`);
const NUMBER = /^\p{Nd}+([:.,٫]\p{Nd}+)*$/u;
const CHAIN_STARTS = wordsOf("from من");
const ARABIC_CNN = wordsOf("سي سى السي السى"); // "سي إن إن" is the name of a broadcaster
const CAPITAL = /^\p{Uppercase}/u;
const SMALL = /^\p{Lowercase}/u;
const ONLY_LETTERS = /^\p{L}+$/u;

// A word that still stands after the slips before it are gone.
class Word {
  constructor(index, text) {
    this.index = index; // its place in the list
    this.text = text;
    this.plain = plain(text); // as in the rules: without marks and harakat, in small letters
    this.isFixed = false; // part of a fix already, so no other fix may replace it
  }

  // The punctuation after the word.
  get mark() {
    return this.text.slice(trimEnd(this.text).length);
  }
}

// The slips in these words, in order: [{ start, stop, text, isSure, reason }]. `words` are [{ text, start, end }].
// A list that grew by more words gives the same fixes again, and perhaps more: nothing is taken back.
export function findSlips(lists, words, language) {
  const rules = RULES[language];
  if (!rules) return [];
  const spoken = words.map(({ text }, index) => new Word(index, text));
  const isPart = words.length > 0 && words[0].start > LATE_START;
  const found = [
    ...repeats(spoken, rules, isPart), ...cutWords(spoken, lists.commonOf(language)), ...corrections(spoken, words, rules),
  ];
  // Where two overlap, the one that was known first stays: it may be on the page already.
  found.sort((a, b) => a.needs - b.needs || a.fix.start - b.fix.start);
  const fixes = [];
  for (const { fix } of found) {
    if (fixes.every((other) => fix.stop <= other.start || other.stop <= fix.start)) fixes.push(fix);
  }
  return fixes.sort((a, b) => a.start - b.start);
}

const makeFix = (start, stop, text, isSure) => ({ start, stop, text, isSure, reason: "slip" });

function trimEnd(text) {
  let end = text.length;
  while (end && MARKS.has(text[end - 1])) end--;
  return text.slice(0, end);
}

function trimMarks(text) {
  const rest = trimEnd(text);
  let start = 0;
  while (start < rest.length && MARKS.has(rest[start])) start++;
  return rest.slice(start);
}

// A word as it is compared.
const plain = (text) => trimMarks(text.replace(HARAKAT, "").replaceAll("’", "'")).toLowerCase();

// Words and short phrases that are said twice in a row. `needs` is how many words had to be heard to be certain.
function* repeats(spoken, rules, isPart) {
  const kept = [];
  for (const word of spoken) {
    kept.push(word);
    const following = spoken[word.index + 1];
    for (let size = 1; size <= LONGEST_PHRASE && 2 * size <= kept.length; size++) {
      const [first, second] = [kept.slice(-2 * size, -size), kept.slice(-size)];
      if (!areSame(first, second)) continue;
      const before = kept[kept.length - 2 * size - 1];
      if (!before && isPart) continue; // the word that shows it was meant may be missing; it was judged before, with that word
      const judged = judge(first, second, before, following, rules);
      const fix = judged && join(first, second, judged.isSure);
      if (fix) {
        yield { needs: word.index + 1 + Number(judged.needsFollowing), fix };
        kept.length -= size;
        break;
      }
    }
  }
}

// Whether two phrases are the same. Harakat count: "مَن مِن" are two words.
function areSame(first, second) {
  return first.every((one, i) => one.plain === second[i].plain
    && trimMarks(one.text).toLowerCase() === trimMarks(second[i].text).toLowerCase());
}

// Whether a repeat is a sure slip, and whether the word after it was needed to tell; null if it may be meant.
function judge(first, second, before, following, rules) {
  const both = [...first, ...second];
  if (both.some((word) => !word.plain || [...word.text].some((c) => QUOTES.has(c)))) return null; // words that are talked about
  if ([...first.slice(0, -1), ...second.slice(0, -1)].some((word) => word.mark)) return null;
  if (hasEnd(first.at(-1)) || hasEnd(second.at(-1))) return null; // "I said the. The end": two sentences
  const last = first.at(-1).plain;
  if (first.length === 1) {
    if (before && ARABIC_CNN.has(before.plain)) return null;
    if (rules.pronouns.has(last) && before && rules.asking.has(before.plain)) return null; // "my brother and I, I think"
    if (rules.unfinished.has(last) && trimMarks(first[0].text) !== "A") return { isSure: true, needsFollowing: false }; // "vitamin A a day"
    if (!rules.doubtful.has(last) && !(rules.anyWordDoubtful && isOrdinary(first[0], rules))) return null;
  } else {
    const plains = first.map((word) => word.plain);
    if (first.length === 2 && plains[0] === plains[1]) return null; // "no no no no"
    if (!following || following.plain === plains[0]) return null; // "from house to house to house"
    if (before && CHAIN_STARTS.has(before.plain)) return null; // "من وجهة إلى وجهة إلى أخرى"
    // "حي على الصلاة حي على الصلاة حي على الفلاح": the repeat began earlier, and was meant
    if (before && before.plain === last) return null;
    const asks = rules.pronouns.has(last) && rules.asking.has(plains.at(-2));
    const nests = plains.slice(1).includes("of"); // "the best of the best of the class"
    // With a comma between them it may be a line of a song: "اکھیاں نے، اکھیاں نے ماریا".
    if (rules.unfinished.has(last) && !rules.linking.has(last) && !asks && !nests && !first.at(-1).mark) {
      return { isSure: true, needsFollowing: true };
    }
    if (rules.linking.has(plains[0]) || rules.linking.has(last)) return null;
    if (!rules.doubtful.has(last) && !rules.anyWordDoubtful) return null;
    if (plains.every((word) => rules.meant.has(word) || NUMBER.test(word))) return null; // "bye bye", "five six five six"
    if (first.every((word) => CAPITAL.test(word.text)) || plains.some((word) => WORSHIP.has(word))) return null; // "New York New York"
  }
  // From here on only a suggestion, and only inside a sentence: at its end, and three times, is emphasis or a song.
  if (first.at(-1).mark || second.at(-1).mark || !following || following.plain === first[0].plain) return null;
  if (before && before.plain === last) return null;
  // The recogniser heard a new sentence: "somewhere to come in In fact"
  if (CAPITAL.test(second[0].text) && !CAPITAL.test(first[0].text)) return null;
  return { isSure: false, needsFollowing: true };
}

// Not a name, a number, a single letter or a word that is often doubled on purpose.
function isOrdinary(word, rules) {
  return [...word.plain].length > 1 && ONLY_LETTERS.test(word.plain.replaceAll("'", "")) && !rules.meant.has(word.plain)
    && (word.index === 0 || SMALL.test(word.text));
}

// Keep the first copy, which has the capital letter, with the punctuation of the second.
function join(first, second, isSure) {
  const [last, end] = [first.at(-1), second.at(-1)];
  if (!last.mark && !end.mark) {
    // A fix inside it came first.
    if (end.index - second[0].index !== second.length - 1 || second.some((word) => word.isFixed)) return null;
    return makeFix(second[0].index, end.index + 1, "", isSure);
  }
  if (end.index - first[0].index !== 2 * first.length - 1 || [...first, ...second].some((word) => word.isFixed)) return null;
  last.text = trimEnd(last.text) + end.mark;
  for (const word of first) word.isFixed = true;
  return makeFix(first[0].index, end.index + 1, first.map((word) => word.text).join(" "), isSure);
}

// A word that broke off and was started again: "tomor tomorrow". Only suggested: it may be a rare word.
function* cutWords(spoken, common) {
  for (let i = 1; i < spoken.length; i++) {
    const [cut, whole] = [spoken[i - 1], spoken[i]];
    if ([...cut.plain].length >= SHORTEST_CUT && whole.plain !== cut.plain && whole.plain.startsWith(cut.plain)
      && !hasEnd(cut) && (cut.index === 0 || !CAPITAL.test(cut.text)) // "Cath Catherine"
      && !common.has(letters(cut.plain)) && common.has(letters(whole.plain))) {
      yield { needs: whole.index + 1, fix: takeBack(spoken, cut.index, whole.index) };
    }
  }
}

// What a speaker takes back with a word such as "no" or "I mean". Never sure: "no" has too many uses.
function* corrections(spoken, words, rules) {
  for (let start = 1; start < spoken.length; start++) {
    for (const size of [4, 3, 2, 1]) {
      const stop = start + size;
      const need = rules.markers.get(spoken.slice(start, stop).map((word) => word.plain).join(" "));
      if (stop >= spoken.length || !need) continue;
      const fix = standsApart(spoken, words, start, stop, need) && replaced(spoken, start, stop, rules);
      if (fix) yield { needs: stop + 2, fix };
      break;
    }
  }
}

// Whether the pauses around a marker show that it is one. The recogniser writes some of them as commas.
function standsApart(spoken, words, start, stop, need) {
  if (/[?؟]/.test(spoken[start - 1].mark)) return false; // "On Monday? No, on Tuesday": an answer
  const isPause = (i) => Boolean(spoken[i].mark) || words[i + 1].start - words[i].end >= PAUSE;
  const [before, after] = [isPause(start - 1), isPause(stop - 1)];
  return { clear: true, pause: before || after, pauses: before && after }[need];
}

// Takes back the words before a marker (from `start` up to `stop`) that the words after it replace; null if none are.
function replaced(spoken, start, stop, rules) {
  const [next, following] = [spoken[stop], spoken[stop + 1]];
  if (!following) return null;
  // "on Monday, no, on Tuesday"
  if (rules.openers.has(next.plain)) {
    for (let first = start - 1; first >= Math.max(0, start - LONGEST_CORRECTED); first--) {
      if (first < start - 1 && hasEnd(spoken[first])) return null;
      if (spoken[first].plain === next.plain) return takeBack(spoken, first, stop);
    }
  }
  const old = spoken[start - 1];
  // "پیر کو، نہیں، منگل کو"
  if (rules.closers.has(old.plain) && following.plain === old.plain && start >= 2) {
    const isOther = spoken[start - 2].plain !== next.plain && !hasEnd(spoken[start - 2]);
    return isOther ? takeBack(spoken, start - 2, stop) : null;
  }
  // "Monday, no, Tuesday"
  if (old.plain === next.plain) return null;
  const areOneKind = rules.kinds.some((kind) => kind.has(old.plain) && kind.has(next.plain));
  const areNumbers = NUMBER.test(old.plain) && NUMBER.test(next.plain);
  return areOneKind || areNumbers ? takeBack(spoken, start - 1, stop) : null;
}

// Whether a sentence ends after this word.
const hasEnd = (word) => [...word.mark].some((c) => END_MARKS.has(c));

// Remove the words from `first` up to `stop`, and keep a capital letter at the start of the sentence.
function takeBack(spoken, first, stop) {
  const [old, next] = [spoken[first].text, spoken[stop].text];
  if (CAPITAL.test(old) && SMALL.test(next)) {
    const [initial, ...rest] = next;
    return makeFix(first, stop + 1, initial.toUpperCase() + rest.join(""), false);
  }
  return makeFix(first, stop, "", false);
}
