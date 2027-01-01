// Finds names and phrases that the recogniser wrote as whatever sounds near in the chosen language. A port of
// murmurink/fixes/phrases.py, where the reasons for the rules and limits are. tests/engine/test_corrections.py compares
// the two on thousands of sentences: change both together.
import { length, split } from "../like-python.js";
import {
  CHEAPEST_CHANGE, CHEAPEST_DROP, STRONG, UNLIKE, VOWELS, WORD, changeCost, consonants, distance, lastStrong, letters,
  remember, simple, soundOf, strength,
} from "./letters.js";
import { makePhrase } from "./lists.js";

const MOST_WORDS = 7; // one phrase is often heard as many short words
const MOST_WORDS_BY_SOUND = 5; // "a salam or lake um"
// How far a sound may be from a phrase, by the number of strong consonants.
const SURE = { 3: 0.07, 4: 0.13, 5: 0.18, 6: 0.16, 7: 0.23 };
const MAYBE = { 3: 0.1, 4: 0.16, 5: 0.24, 6: 0.28, 7: 0.36 };
const MOST_STRENGTH = 7;
const MAYBE_CONSONANTS = 3;
const WORTH_A_WORD = 0.2; // a word at the edge of a phrase must bring the sound at least this much nearer
// Words that often come after a phrase, so they are not surely its misheard end ("Shukra in the morning").
const FOLLOWERS = new Set(("i im ive ill id am you we he she it they this that is are was a an the all and or but so if"
  + " in on at to of for from with my your our will can").split(" "));
const CLEAR_LEAD = 0.05; // a second phrase that is this near makes the choice a guess

export class PhraseFinder {
  constructor(lists) {
    this.lists = lists;
    this.prepared = { name: null, index: null };
  }

  // Phrases and own words that were written wrongly, in the order of the text. `words` are [{ text, start, end }], own
  // words [{ text, heard }]. A fix is { start, stop, text, isSure, reason } for the words from `start` up to `stop`.
  find(words, language, ownWords = []) {
    const index = this.prepare(language, ownWords);
    const texts = words.map(({ text }) => text);
    const found = matches(texts, index);
    found.sort((a, b) => Number(b.isSure) - Number(a.isSure) || rank(a) - rank(b));
    const [fixes, taken] = [[], new Set()];
    for (const { start, stop, phrase, isSure } of found) {
      const places = Array.from({ length: stop - start }, (_, i) => start + i);
      if (places.some((place) => taken.has(place))) continue;
      places.forEach((place) => taken.add(place));
      if (phrase) fixes.push({ start, stop, text: withMarks(phrase.text, texts[start], texts[stop - 1]), isSure, reason: phrase.reason });
    }
    return fixes.sort((a, b) => a.start - b.start);
  }

  // Everything to look for. Kept, because the same is asked many times during a recording.
  prepare(language, ownWords) {
    const name = JSON.stringify([language, ownWords.map(({ text, heard }) => [text, heard])]);
    if (this.prepared.name === name) return this.prepared.index;
    const common = this.lists.commonOf(language);
    const phrases = [...this.lists.phrasesOf(language)];
    const known = new Map(phrases.map((phrase) => [JSON.stringify(phrase), phrase]));
    for (const { text, heard = [] } of ownWords) {
      // The user may have corrected "their" to "there" once; that must not change every "their".
      const spellings = { heard: heard.filter((one) => !isOrdinary(one, common)), maybe: heard.filter((one) => isOrdinary(one, common)) };
      const phrase = makePhrase(text, spellings, { reason: "own_word" });
      const key = JSON.stringify(phrase);
      if (!known.has(key)) known.set(key, phrase);
      phrases.push(known.get(key)); // the same entry twice is the same object, because they are compared later
    }
    // Arabic script leaves out short vowels, so different words look as if they sound the same.
    this.prepared = { name, index: new Index(phrases, common, language === "en") };
    return this.prepared.index;
  }
}

// Whether people may also say and mean this. Three ordinary words that make no name are rare enough.
function isOrdinary(spelling, common) {
  const words = split(simple(spelling));
  return words.length < 3 && words.every((word) => common.has(word));
}

// More words win if they are about as near: they explain more.
const rank = (match) => match.distance - 0.03 * (match.stop - match.start);

// All phrases of one language and one user, prepared for searching.
class Index {
  constructor(phrases, common, trustsSound) {
    this.trustsSound = trustsSound; // otherwise sound alone only leads to suggestions
    this.ordinary = common;
    this.fine = new Set(phrases.flatMap(({ fine }) => fine));
    this.parts = new Set([...this.fine].flatMap(split)); // "Mubarak" alone is right too
    this.known = new Map(); // by letters, because word borders are unsure
    // The user's words come last, so they win over the list.
    for (const phrase of phrases) {
      for (const spelling of phrase.maybe) this.known.set(letters(spelling), { phrase, isSure: false });
      for (const spelling of [simple(phrase.text), ...phrase.also, ...phrase.heard]) {
        if (letters(spelling)) this.known.set(letters(spelling), { phrase, isSure: true });
      }
    }
    this.listed = new Set([...this.fine, ...phrases.flatMap(({ also, heard, maybe }) => [...also, ...heard, ...maybe])]);
    this.longest = Math.max(0, ...[...this.known.keys(), ...this.fine].map(length)) + 3;
    this.sounds = new Map(phrases.map((phrase) => [phrase, soundsOf(phrase)]));
    this.targets = phrases.filter(({ bySound }) => bySound).flatMap((phrase) =>
      this.sounds.get(phrase).filter((sound) => consonants(sound) >= MAYBE_CONSONANTS)
        .map((sound) => ({ sound, phrase, size: consonants(sound), counts: countSounds(sound) })));
    this.nearest = remember((sound) => this.findNearest(sound));
  }

  // A word that somebody may have meant.
  isCommon(word) {
    return this.ordinary.has(word) || this.parts.has(word);
  }

  isOrdinary(words) {
    return words.every((word) => !word || this.ordinary.has(word));
  }

  // How far some words are from one phrase, not divided by its length.
  cost(words, phrase) {
    const heard = soundOf(words);
    return Math.min(...this.sounds.get(phrase).map((sound) => distance(heard, sound)));
  }

  // Whether the last strong consonant is still to come: "asalam will like" has no m for "alaikum".
  isCutOff(words, phrase) {
    const heard = soundOf(words);
    let [whole, least] = [null, Infinity];
    for (const sound of this.sounds.get(phrase)) {
      const far = distance(heard, sound);
      if (far < least) [whole, least] = [sound, far];
    }
    const [mine, last] = [lastStrong(heard), lastStrong(whole)];
    return Boolean(mine && last) && changeCost(mine, last) >= UNLIKE;
  }

  // Whether the last word brings the missing end: "asalam will like" + "him", but not + "my" or "I'm".
  isCompleted(words, phrase) {
    const [shorter, whole] = [words.slice(0, -1).join(" "), words.join(" ")];
    const endsInVowel = (sound) => !sound || VOWELS.includes(sound.at(-1)); // as in Python, where "" is in every text
    return words.length > 1 && !FOLLOWERS.has(words.at(-1))
      && endsInVowel(soundOf(whole)) === endsInVowel(soundOf(phrase.fine[0]))
      && this.isCutOff(shorter, phrase) && !this.isCutOff(whole, phrase)
      && this.cost(whole, phrase) < this.cost(shorter, phrase);
  }

  // The phrase that sounds most like this, how far it is per consonant, and whether it is the only one near; or null.
  findNearest(sound) {
    const size = consonants(sound);
    const limit = MAYBE[Math.min(strength(sound), MOST_STRENGTH)];
    if (size < MAYBE_CONSONANTS || limit === undefined || !this.targets.length) return null;
    const best = new Map();
    for (const { target, least, longer } of this.likely(sound, size)) {
      // Only the nearest counts, and whatever is almost as near.
      const enough = Math.min(limit, ...best.values()) + CLEAR_LEAD;
      if (least > enough) break;
      const far = distance(sound, target.sound, enough * longer) / longer;
      best.set(target.phrase, Math.min(far, best.get(target.phrase) ?? far));
    }
    if (!best.size) return null;
    let [phrase, far] = [null, Infinity];
    for (const [other, distance] of best) if (distance < far) [phrase, far] = [other, distance];
    const isOnlyOne = [...best].every(([other, distance]) => other.text === phrase.text || distance - far >= CLEAR_LEAD);
    return { phrase, far, isOnlyOne };
  }

  // Comparing two sounds is slow, so first count: how much must at least change to get the same consonants?
  likely(sound, size) {
    const mine = countSounds(sound);
    const found = [];
    for (const target of this.targets) {
      let [more, fewer] = [0, 0];
      for (let i = 0; i < mine.length; i++) {
        const extra = target.counts[i] - mine[i];
        if (extra > 0) more += extra;
        else fewer -= extra;
      }
      if (more + fewer > 2 + Math.floor(size / 3)) continue;
      const longer = Math.max(target.size, size);
      const least = (Math.min(more, fewer) * CHEAPEST_CHANGE + Math.abs(more - fewer) * CHEAPEST_DROP) / longer;
      found.push({ target, least, longer });
    }
    return found.sort((a, b) => a.least - b.least);
  }
}

// How a phrase and its known mishearings sound.
function soundsOf(phrase) {
  const found = [...phrase.fine, ...phrase.heard].map(soundOf);
  // Many speakers drop an r at the end, and the recogniser then writes "Muzaffer" for "Muzaffar".
  const dropped = found.filter((sound) => /[aiu]r$/.test(sound)).map((sound) => sound.slice(0, -1));
  return [...new Set([...found, ...dropped])];
}

// How often each strong consonant occurs.
function countSounds(sound) {
  const counts = new Int16Array(STRONG.length);
  for (const c of sound) if (STRONG.includes(c)) counts[STRONG.indexOf(c)]++;
  return counts;
}

// Every place that is or may be a phrase; they may overlap. A match without a phrase means: this is right, leave it.
function matches(texts, index) {
  const pieces = texts.map(core);
  const rare = pieces.map((piece) => Boolean(piece) && !index.isCommon(piece) && !HAS_DIGIT.test(piece));
  const found = [];
  pieces.forEach((first, start) => {
    let joined = "";
    for (let stop = start + 1; stop <= Math.min(start + MOST_WORDS, pieces.length); stop++) {
      const last = pieces[stop - 1];
      if (!first || ONLY_DIGITS.test(last)) break;
      joined += last;
      if (length(joined) > index.longest) break;
      if (last) {
        let match = judge(start, stop, joined, pieces, rare.slice(start, stop).some(Boolean), index);
        if (match?.phrase) match = isTight(match, texts, pieces, index) ? withItsEnd(match, texts, pieces, index) : null;
        if (match) found.push(match);
      }
      if (stop < texts.length && isNewSentence(texts[stop - 1], texts[stop])) break;
    }
  });
  return found;
}

// Whether every word at the edges belongs to the phrase: "al hamdulillah I" must not swallow the "I".
function isTight(match, texts, pieces, index) {
  const words = pieces.slice(match.start, match.stop);
  const text = words.join(" ");
  if (index.listed.has(words.filter(Boolean).join(" "))) return true;
  const { phrase } = match;
  const cost = index.cost(text, phrase);
  const hasPause = words.length > 1 && MARK_AT_END.test(texts[match.stop - 2]);
  const bringsTheEnd = !hasPause && index.isCompleted(words, phrase);
  if (words.length > 1 && index.ordinary.has(words.at(-1)) && !bringsTheEnd) {
    // "asalam will like my": the m is there, but "my" is no end of "alaikum"
    if (index.isCutOff(words.slice(0, -1).join(" "), phrase) && !index.isCutOff(text, phrase)) return false;
  }
  for (let first = 0; first < words.length; first++) {
    for (let last = first + 1; last <= words.length; last++) {
      const inner = words.slice(first, last).filter(Boolean).join(" ");
      const leftOut = words.length - (last - first);
      if (!leftOut || !inner) continue;
      if (index.isOrdinary([...words.slice(0, first), ...words.slice(last)])) {
        if (index.listed.has(inner)) return false; // "Jazakallah here" is a listed phrase and an ordinary word
        const near = index.nearest(soundOf(inner));
        // "of Iqbel it" is Iqbal and two ordinary words, not Iqbaliyat
        if (near && near.phrase !== phrase && near.far <= match.distance) return false;
      }
      const isWithoutEnd = first === 0 && last === words.length - 1;
      const worth = bringsTheEnd && isWithoutEnd ? 0 : WORTH_A_WORD * leftOut;
      if (index.cost(inner, phrase) < cost + worth) return false;
    }
  }
  return true;
}

// Do not surely replace a part of a phrase, because the rest would stay behind as a scrap.
function withItsEnd(match, texts, pieces, index) {
  const words = pieces.slice(match.start, match.stop);
  if (index.known.has(words.join(""))) return match;
  if (FOLLOWERS.has(words.at(-1)) && words.length > 1) return { ...match, isSure: false };
  if (MARK_AT_END.test(texts[match.stop - 1]) || !index.isCutOff(words.join(" "), match.phrase)) return match;
  if (match.stop === texts.length) return null; // the end may be the next word, and a fix that is sent now would be in its way
  return { ...match, isSure: false };
}

// What one group of words is.
function judge(start, stop, joined, pieces, isRare, index) {
  const words = pieces.slice(start, stop).filter(Boolean).join(" ");
  if (index.fine.has(words)) return { start, stop, phrase: null, isSure: true, distance: 0 };
  const known = index.known.get(joined);
  if (known && (isRare || index.listed.has(words))) return { start, stop, ...known, distance: 0 }; // "as if" is not the name Asif
  if (!isRare || stop - start > MOST_WORDS_BY_SOUND) return null;
  const sound = soundOf(words);
  const near = index.nearest(sound);
  if (!near) return null;
  const { phrase, far, isOnlyOne } = near;
  const strong = Math.min(strength(sound), MOST_STRENGTH);
  // The list was checked against a lot of text, the user's words were not: "Noman" would replace every "Newman".
  const isLongEnough = strong >= 4 || far === 0;
  // The same with an ordinary word at the edge: "embree in" is not surely Ambreen.
  const hasStrangeEdges = !index.ordinary.has(pieces[start]) && !index.ordinary.has(pieces[stop - 1]);
  const isSafe = phrase.reason !== "own_word" || (isLongEnough && hasStrangeEdges);
  if (index.trustsSound && isOnlyOne && isSafe && far <= (SURE[strong] ?? -1)) return { start, stop, phrase, isSure: true, distance: far };
  if (far <= (MAYBE[strong] ?? -1)) return { start, stop, phrase, isSure: false, distance: far };
  return null;
}

const HAS_DIGIT = /\p{Nd}/u;
// str.isdigit(): also small and circled digits.
const ONLY_DIGITS = new RegExp("^[\\p{Nd}²³¹\u1369-\u1371\u19da\u2070\u2074-\u2079\u2080-\u2089\u2460-\u2468\u2474-\u247c\u2488-\u2490"
  + "\u24ea\u24f5-\u24fd\u24ff\u2776-\u277e\u2780-\u2788\u278a-\u2792\u{10a40}-\u{10a43}\u{10e60}-\u{10e68}\u{11052}-\u{1105a}"
  + "\u{1f100}-\u{1f10a}]+$", "u");
const SENTENCE_END = new RegExp(`[.?!؟۔][^${WORD}]*$`, "u");
const MARK_AT_END = new RegExp(`[.,;:?!،؛؟۔][^${WORD}]*$`, "u");
const ENDING = new RegExp(`(?:['’]s)?[^${WORD}]*$`, "u");
const MARKS_BEFORE = new RegExp(`^[^${WORD}]*`, "u");
const SMALL = /^\p{Lowercase}/u;
const CAPITAL = /^\p{Uppercase}/u;

// Whether a sentence ends between two words. The recogniser also puts full stops inside strange phrases.
const isNewSentence = (word, following) => SENTENCE_END.test(word) && !SMALL.test(following);

// A word and what stays behind it when it is replaced: 's and marks.
function withoutEnding(word) {
  const [ending] = ENDING.exec(word);
  return [word.slice(0, word.length - ending.length), ending];
}

// The letters that count when a word is compared.
const core = remember((word) => letters(withoutEnding(word)[0]));

// Put the marks around the replaced words around the new text, and keep a capital.
function withMarks(text, first, last) {
  const before = letters(first) ? MARKS_BEFORE.exec(first)[0] : "";
  if (CAPITAL.test(first.slice(before.length))) {
    const [initial, ...rest] = text;
    text = initial.toUpperCase() + rest.join("");
  }
  return before + text + withoutEnding(last)[1];
}
