// Finds slips of the tongue: words said twice by accident, and corrections such as "on Monday, no, on Tuesday". A port of
// murmurink/fixes/slips.py, where the reasons for the rules are. tests/engine/test_corrections.py compares the two, the
// word lists included: change both together.
//
// Removing a word that was meant is much worse than leaving a slip. So only a repeat that no grammar allows is sure, and
// a sentence that starts twice and then goes further without a mark.
import { letters } from "./letters.js";

const LONGEST_PHRASE = 8; // words
const LONGEST_TAIL = 2; // words that a speaker drops when he goes on differently: "I went to the, I went home"
const LONGEST_CORRECTED = 4; // words that a correction may take back
const LONG_PHRASE = 4; // words; so many in the same order are no list, even with a comma among them
const SHORTEST_CUT = 3; // letters; less than that starts too many words
const PAUSE = 0.25; // seconds; sets off a "no" that corrects from one that belongs to the sentence
const RESTART_PAUSE = 0.5; // seconds; the times of short words end early, so 0.3 between two words is normal
const LATE_START = 5; // seconds; a list that starts later is only the last part of a recording

const COMMAS = new Set(",،");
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
//   leading: something must follow: "I went to. I went to the market" is a slip in spite of the full stop
//   stranded: except after these: "I don't want to. I don't want to go"
//   dangling: a sentence can end here ("Yes, it was."), but hardly without a mark
//   joining: a new clause starts after these
//   numbers: "five zero one five zero one two" is a telephone number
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
      again etc same half fifty-fifty out up down on again's mama papa dada baby daddy mommy mummy`),
    linking: wordsOf("and or after by to upon of on in within over for more less but step day"),
    asking: wordsOf(`am are is was were do does did can could shall should will would have has had may might must
      and or than as like not don't can't aren't won't here there where how what who whom`),
    pronouns: wordsOf("i we they"),
    leading: wordsOf(`the a an my your our their its to of i'm we're you're they're i've we've you've they've i'll we'll
      you'll they'll he'll she'll it'll i'd we'd they'd there's let's`),
    stranded: wordsOf(`want wants wanted have has had need needs needed going go used like liked love able got supposed how
      try tried trying ought hope happy glad ready plan meant allowed refuse where nice listen talk look`),
    dangling: wordsOf(`to of at for with from into about is are was were am be been has will would could should must
      might my his her very just not don't didn't can't won't isn't wasn't couldn't wouldn't`),
    joining: wordsOf("and but or because if so then that when"),
    numbers: wordsOf(`zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy
      eighty ninety hundred thousand million billion trillion double triple point`),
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
    leading: wordsOf("في على إلى الى عن التي الذي الذين اللي اللى لقد هل لن"),
    stranded: new Set(),
    dangling: wordsOf("من مع إن ان أن كان كانت هذا هذه لم ما بين حتى"),
    joining: wordsOf("و أو لكن ولكن لأن إذا اذا ثم أن إن ان"),
    numbers: wordsOf(`صفر واحد اثنان اثنين إثنين ثلاثة ثلاث أربعة اربعة أربع خمسة خمس ستة ست سبعة سبع ثمانية ثمان تسعة تسع
      عشرة عشر عشرون عشرين ثلاثون ثلاثين أربعون أربعين خمسون خمسين ستون ستين سبعون سبعين ثمانون ثمانين تسعون تسعين
      مئة مائة ألف الف مليون`),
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
    leading: new Set(),
    stranded: new Set(),
    dangling: wordsOf("کو کا کے کی سے پر میں"),
    joining: wordsOf("کہ اور لیکن مگر اگر یا کیونکہ تو پھر"),
    numbers: wordsOf(`صفر زیرو ایک دو تین چار پانچ چھ چھے سات آٹھ نو دس گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس بیس
      تیس چالیس پچاس ساٹھ ستر اسی نوے سو ہزار لاکھ کروڑ ڈبل ٹرپل`),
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
  alhamdulillah الله اللهم سبحان والله بالله لله رب ربي ربنا ربكما آمين اللہ اللّٰہ رب آمین مولا`);
const CALLS = wordsOf("يا اے o oh"); // "يا رب العالمين يا رب العالمين ارحمنا"
const NUMBER = /^\p{Nd}+([:.,٫]\p{Nd}+)*$/u;
const CHAIN_STARTS = wordsOf("from من");
const ARABIC_CNN = wordsOf("سي سى السي السى"); // "سي إن إن" is the name of a broadcaster
const CAPITAL = /^\p{Uppercase}/u;
const SMALL = /^\p{Lowercase}/u;
const PHRASE_MARKS = new Set(",،.…۔"); // that the recogniser may put into a pause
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
    ...repeats(spoken, words, rules, isPart), ...cutWords(spoken, lists.commonOf(language)), ...corrections(spoken, words, rules),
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

// Words and phrases that are said twice in a row, and starts that go on differently the second time. `needs` is how many
// words had to be heard to be certain.
function* repeats(spoken, words, rules, isPart) {
  const kept = [];
  for (const word of spoken) {
    kept.push(word);
    const following = spoken[word.index + 1];
    let found = repeatedWord(kept, following, rules, isPart);
    if (following) {
      found ??= repeatedPhrase(kept, words, following, rules, isPart) ?? otherWayOn(kept, words, following, rules, isPart);
    }
    if (!found) continue;
    yield { needs: word.index + 1 + Number(found.needsFollowing), fix: found.fix };
    kept.length -= found.removed;
  }
}

// A fix if the last two words are the same, with how many words it removes and whether `following` was needed; or null.
function repeatedWord(kept, following, rules, isPart) {
  const [before, first, second] = [kept.at(-3), kept.at(-2), kept.at(-1)];
  if (!first || !areSame([first], [second])) return null;
  if (!before && isPart) return null; // the word that shows it was meant may be missing; it was judged before, with that word
  const judged = judge(first, second, before, following, rules);
  const fix = judged && join([first], [second], judged.isSure);
  return fix && { fix, removed: 1, needsFollowing: judged.needsFollowing };
}

// The same for a phrase that comes twice or more often at the end of `kept`.
function repeatedPhrase(kept, words, following, rules, isPart) {
  for (let size = 2; size <= LONGEST_PHRASE && 2 * size <= kept.length; size++) {
    const last = kept.slice(-size);
    if (following.plain === last[0].plain) continue; // another copy may come: "from house to house to house"
    const copies = [last];
    let start = kept.length - size;
    while (start >= size && areSame(kept.slice(start - size, start), last)) {
      start -= size;
      copies.unshift(kept.slice(start, start + size));
    }
    if (copies.length === 1 || (start === 0 && isPart)) continue;
    const isSure = judgePhrase(copies, kept.slice(Math.max(0, start - 2), start), startsClause(kept, start, words, rules), rules);
    const fix = isSure === null ? null : join(copies[0], copies.slice(1).flat(), isSure);
    if (fix) return { fix, removed: (copies.length - 1) * size, needsFollowing: true };
  }
  return null;
}

// A start that breaks off and goes on differently: "I went to the, I went to a market", "I want, I wanted to say".
function otherWayOn(kept, words, following, rules, isPart) {
  for (let tail = 1; tail <= LONGEST_TAIL; tail++) {
    for (let size = 1; size <= LONGEST_PHRASE && 2 * size + tail <= kept.length; size++) {
      const start = kept.length - 2 * size - tail;
      const [first, dropped, second] = [kept.slice(start, start + size), kept.slice(start + size, -size), kept.slice(-size)];
      if (!areSame(first, second) || (start === 0 && isPart) || !startsClause(kept, start, words, rules)) continue;
      const isSure = judgeOtherWay(first, dropped, second, following, rules);
      const removed = [...dropped, ...second];
      if (isSure === null || !areTogether(removed)) continue;
      const fix = makeFix(removed[0].index, removed.at(-1).index + 1, "", isSure);
      return { fix, removed: removed.length, needsFollowing: true };
    }
  }
  return null;
}

// Whether a sentence or a part of one starts with this word of `kept`, as marks, pauses and "and" show.
function startsClause(kept, start, words, rules) {
  if (start === 0) return true;
  const [before, first] = [kept[start - 1], kept[start]];
  return Boolean(before.mark) || rules.joining.has(before.plain)
    || words[first.index].start - words[first.index - 1].end >= RESTART_PAUSE;
}

// Whether two phrases are the same. Harakat count: "مَن مِن" are two words.
function areSame(first, second) {
  return first.every((one, i) => one.plain === second[i].plain
    && trimMarks(one.text).toLowerCase() === trimMarks(second[i].text).toLowerCase());
}

// Whether a repeated word is a sure slip, and whether the word after it was needed to tell; null if it may be meant.
function judge(first, second, before, following, rules) {
  if (!isPlainSpeech([first, second]) || hasEnd(second)) return null;
  // "I said the. The end": two sentences; but "Famous singers. singers from" is one
  const isBroken = hasEnd(first) && [".", "...", "…"].includes(first.mark) && SMALL.test(second.text) && Boolean(following);
  if (hasEnd(first) && !isBroken) return null;
  if (before && ARABIC_CNN.has(before.plain)) return null;
  if (rules.pronouns.has(first.plain) && before && rules.asking.has(before.plain)) return null; // "my brother and I, I think"
  if (rules.unfinished.has(first.plain) && trimMarks(first.text) !== "A") {
    return { isSure: true, needsFollowing: isBroken }; // "vitamin A a day"
  }
  if (!rules.doubtful.has(first.plain) && !(rules.anyWordDoubtful && isOrdinary(first, rules))) return null;
  // From here on only a suggestion, and only inside a sentence: at its end, and three times, is emphasis or a song.
  if ((first.mark && !isBroken) || second.mark || !following || following.plain === first.plain) return null;
  if (before?.plain === first.plain || isNewSentence(first, second)) return null;
  return { isSure: false, needsFollowing: true };
}

// Whether a repeated phrase, after which the sentence goes on, is a sure slip; null if it may be meant. `earlier` are the
// two words before the first copy.
function judgePhrase(copies, earlier, isStart, rules) {
  const [first, second] = [copies[0], copies.at(-1)];
  const plains = first.map((word) => word.plain);
  const [last, isShort] = [plains.at(-1), first.length === 2];
  const end = second.at(-1);
  if (!isPlainSpeech(copies.flat()) || hasEnd(end)) return null;
  const inside = copies.flatMap((copy) => copy.slice(0, -1).flatMap((word) => [...word.mark]));
  if (inside.length && (first.length < LONG_PHRASE || inside.some((mark) => !COMMAS.has(mark)))) {
    return null; // "red, green, red, green"
  }
  const different = new Set(plains).size;
  if (different === 1) return null; // "no no no no"
  if (earlier.length && CHAIN_STARTS.has(earlier.at(-1).plain)) return null; // "من وجهة إلى وجهة إلى أخرى"
  if (rules.pronouns.has(last) && rules.asking.has(plains.at(-2))) return null; // "who are we, who are we to judge"
  const between = copies.slice(0, -1).flatMap((copy) => [...copy.at(-1).mark]);
  if (between.some((mark) => !PHRASE_MARKS.has(mark))) return null; // "Do you want to? Do you want to go?"
  const isStop = between.some((mark) => END_MARKS.has(mark) || mark === "…");
  // The recogniser takes a pause for an end, but shows in two ways that it did not hear a new sentence.
  const isBroken = isStop && (first.at(-1).mark.includes("...") || between.includes("…") || SMALL.test(second[0].text));
  // "We tried and we tried and we failed", "day after day after day", "the best of the best of the class",
  // "four feet by four feet by six", "my brain or your brain or your teacher's"
  const isLinking = rules.linking.has(last);
  const isLink = (word) => rules.linking.has(word) && rules.joining.has(word);
  const isChain = isLink(last) || (isLinking && isShort) || (!isStart && plains.slice(1).some(isLink))
    || plains.slice(1, -1).includes("of")
    || (isNumber(plains[0], rules) && (isLinking || rules.leading.has(last)));
  const needsMore = (rules.unfinished.has(last) || rules.leading.has(last)) && !isChain;
  // After a full stop: "I don't want to. I don't want to go", "World War I. World War I was long"
  const canEnd = isStop && !isBroken && (rules.pronouns.has(last) || (last === "to" && rules.stranded.has(plains.at(-2))));
  // With a comma between them two words may be a line of a song: "اکھیاں نے، اکھیاں نے ماریا".
  const endsSame = earlier.at(-1)?.plain === last;
  const beganEarlier = endsSame && (isShort || (earlier.length === 2 && earlier[0].plain === plains.at(-2)));
  if (needsMore && (!between.length || isStart || !isShort) && !canEnd && !beganEarlier) return true;
  // "حي على الصلاة حي على الصلاة حي على الفلاح": the repeat began earlier, and was meant
  if (endsSame) return null;
  const hangs = rules.dangling.has(last) && !isChain;
  if (plains.every((word) => rules.meant.has(word) || [...word].length === 1 || isNumber(word, rules))) {
    return null; // "bye bye", "five six five six"
  }
  if (CALLS.has(plains[0]) || plains.some((word) => WORSHIP.has(word)) || first.every((word) => CAPITAL.test(word.text))) {
    return null; // "New York New York"
  }
  // "I want to go. to go home": of the second copy it often misses the first word.
  if (isBroken && !end.mark) return copies.length === 2 && (!isShort || (SMALL.test(second[0].text) && SMALL.test(first[0].text)));
  if (isStop && isShort) return hangs && isStart ? false : null; // "Thank you. Thank you very much"
  if (isChain && (isLinking || rules.unfinished.has(last) || rules.leading.has(last))) return null;
  if (isShort && rules.linking.has(plains[0])) return null;
  if (end.mark) return null; // it does not go on: "I know, I know, but"
  // A refrain, or a slip where the recogniser took the pause for an end: "I want to go. I want to go home".
  if (between.length) return isStart ? false : null;
  if (isNewSentence(first[0], second[0])) return null;
  if (hangs && (isStart || !isShort)) return true;
  if (!isShort && isStart) {
    // Three times, or a word twice inside it ("day after day"), sounds like emphasis or a song.
    const isNew = CAPITAL.test(second[0].text) && second[0].plain.split("'")[0] !== "i";
    return copies.length === 2 && different === plains.length && !isNew;
  }
  return isShort && !(isStart || rules.doubtful.has(last) || rules.anyWordDoubtful) ? null : false;
}

// Whether the dropped words after a start that is said again are a sure slip; null if both were meant.
function judgeOtherWay(first, dropped, second, following, rules) {
  if (!isPlainSpeech([...first, ...dropped, ...second])) return null;
  if ([...first, ...dropped.slice(0, -1), ...second].some((word) => word.mark)) return null; // "I went to school, I went to work"
  const end = dropped.at(-1);
  if (following.plain === dropped[0].plain || [...end.mark].some((mark) => !PHRASE_MARKS.has(mark))) return null;
  if (first.length > 1 && rules.leading.has(end.plain) && trimMarks(end.text) !== "A") { // "there's plan A, there's plan B"
    if (end.plain !== "to" && end.plain !== "of") return true;
    // "Afraid of being afraid", "what I want to, I want now"; but "I went to, I went home" is a slip.
    return rules.pronouns.has(first[0].plain) ? !rules.stranded.has([...first, ...dropped].at(-2).plain) : null;
  }
  const isCut = dropped.length === 1 && [...end.plain].length >= SHORTEST_CUT && following.plain.startsWith(end.plain);
  return isCut && !hasEnd(end) ? false : null;
}

// No lone signs, and no words that are talked about: they say "and," and mean.
const isPlainSpeech = (words) => words.every((word) => word.plain && ![...word.text].some((c) => QUOTES.has(c)));

// Whether only the second copy has a capital letter: "somewhere to come in In fact".
const isNewSentence = (first, second) => CAPITAL.test(second.text) && !CAPITAL.test(first.text);

// Whether these words stand next to each other on the page, and no other fix replaces one of them.
const areTogether = (words) => words.at(-1).index - words[0].index === words.length - 1 && !words.some((word) => word.isFixed);

const isNumber = (word, rules) => rules.numbers.has(word) || NUMBER.test(word);

// Not a name, a number, a single letter or a word that is often doubled on purpose.
function isOrdinary(word, rules) {
  return [...word.plain].length > 1 && ONLY_LETTERS.test(word.plain.replaceAll("'", "")) && !rules.meant.has(word.plain)
    && !rules.numbers.has(word.plain) && (word.index === 0 || SMALL.test(word.text));
}

// Keep the first copy, which has the capital letter, with the punctuation of the last. `second` may hold two copies.
function join(first, second, isSure) {
  const [last, end] = [first.at(-1), second.at(-1)];
  if (!last.mark && !end.mark) {
    // A fix inside it came first.
    if (!areTogether(second)) return null;
    return makeFix(second[0].index, end.index + 1, "", isSure);
  }
  if (!areTogether([...first, ...second])) return null;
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
