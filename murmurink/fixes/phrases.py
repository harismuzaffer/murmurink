"""Find names and phrases that the recogniser wrote as whatever sounds near in the chosen language.

The recogniser knows one language at a time, so "Assalamu alaikum" in English comes out as "a salam or
lake um". There are two ways to find such places:
- by letters: the words, written without spaces, are a known mishearing;
- by sound: the words sound almost like a phrase, wherever their borders are.
Ruining correct text is worse than missing a phrase. So sound alone changes the text only if the
recogniser wrote something that is no ordinary word; the rest is a suggestion, or nothing.
The measurements behind the limits are in docs/tickets/W2.md.
"""
import re
from collections.abc import Iterator
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from murmurink.fixes import Fix, Heard

PHRASES = Path(__file__).with_name("phrases.txt")
COMMON_WORDS = Path(__file__).with_name("phrases_common_words.txt")  # ordinary words, so not a mishearing
LANGUAGES = ("ar", "en", "ur")

MOST_WORDS = 7  # one phrase is often heard as many short words
MOST_WORDS_BY_SOUND = 5  # "a salam or lake um"
# How far a sound may be from a phrase, by the number of strong consonants (see `distance` and `strength`).
# Short words sound like too many others: "Karen" is not "Quran", but nothing else is like "alhan dulila".
SURE = {3: 0.07, 4: 0.13, 5: 0.18, 6: 0.16, 7: 0.23}
MAYBE = {3: 0.10, 4: 0.16, 5: 0.24, 6: 0.28, 7: 0.36}
MOST_STRENGTH = 7
MAYBE_CONSONANTS = 3
WORTH_A_WORD = 0.2  # a word at the edge of a phrase must bring the sound at least this much nearer (a vowel is 0.25)
# Words that often come after a phrase, so they are not surely its misheard end ("Shukra in the morning").
FOLLOWERS = frozenset("i im ive ill id am you we he she it they this that is are was a an the all and or but so if"
                      " in on at to of for from with my your our will can".split())
CLEAR_LEAD = 0.05  # a second phrase that is this near makes the choice a guess


@dataclass(frozen=True)
class OwnWord:
    """A word of the user: how to write it, and how the recogniser wrote it before."""

    text: str
    heard: tuple[str, ...] | list[str] = ()


@dataclass(frozen=True)
class Phrase:
    """Something to recognise. All spellings but `text` are lower case and without marks, see `simple`."""

    text: str
    fine: tuple[str, ...]  # spellings that stay as they are, `text` among them
    also: tuple[str, ...]  # other usual spellings, changed to `text`
    heard: tuple[str, ...]  # known mishearings
    maybe: tuple[str, ...]  # mishearings that can also be meant
    by_sound: bool = True  # whether to look for other mishearings too
    reason: str = "phrase"


@dataclass(frozen=True)
class Match:
    """A phrase that stands at the words `start` up to `stop`."""

    start: int
    stop: int
    phrase: Phrase | None
    is_sure: bool
    distance: float


# --- letters and sounds ---

MARKS = re.compile(r"[^\w']|_")
VOWEL_SIGNS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640]")  # Arabic; also the lengthening stroke


def letters(text: str) -> str:
    """The text as it is compared: lower case, without spaces, marks and Arabic vowel signs."""
    return MARKS.sub("", VOWEL_SIGNS.sub("", text.lower())).replace("'", "")


def simple(text: str) -> str:
    """The letters of each word, with spaces between the words."""
    return " ".join(filter(None, map(letters, text.split())))


# Spelling to sound, in this order. Capitals are single sounds: S = sh, C = ch, J = j, T = th.
SOUNDS = [
    ("tch", "C"), ("dge", "J"), ("sch", "S"), ("sh", "S"), ("ch", "C"), ("th", "T"), ("dh", "d"), ("ph", "f"),
    ("kh", "k"), ("gh", "g"), ("wh", "w"), ("ck", "k"), ("dj", "J"), ("zh", "J"), ("j", "J"), ("q", "k"), ("x", "ks"),
    ("ce", "si"), ("ci", "si"), ("cy", "si"), ("c", "k"),
]
SCRIPT = str.maketrans({  # Arabic and Urdu letters
    "ا": "a", "أ": "a", "إ": "i", "آ": "a", "ٱ": "a", "ى": "a", "ة": "a", "ء": "", "ؤ": "u", "ئ": "i", "ع": "a",
    "و": "w", "ي": "y", "ی": "y", "ے": "i", "ب": "b", "پ": "p", "ت": "t", "ط": "t", "ٹ": "t", "ث": "T", "ج": "J",
    "چ": "C", "ح": "h", "ه": "h", "ہ": "h", "ھ": "h", "ۃ": "a", "خ": "k", "د": "d", "ض": "d", "ڈ": "d", "ذ": "z",
    "ز": "z", "ظ": "z", "ژ": "J", "ر": "r", "ڑ": "r", "س": "s", "ص": "s", "ش": "S", "غ": "g", "ق": "k", "ك": "k",
    "ک": "k", "گ": "g", "ڤ": "v", "ف": "f", "ل": "l", "م": "m", "ن": "n", "ں": "n",
})
SILENT_END = re.compile("(?<=[a-z]{2})(ah|er)$")  # "Mashaller" for "Mashallah"
VOWELS = "aiu"
NO_VOWELS = str.maketrans("", "", VOWELS)
NOT_STRONG = str.maketrans("", "", VOWELS + "hwy")


@lru_cache(20_000)
def sounds(written: str) -> str:
    """Roughly how some letters sound. Vowels are only a (a), i (e, i) or u (o, u): accents differ most in them."""
    text = SILENT_END.sub("a", written.translate(SCRIPT))
    for spelling, sound in SOUNDS:
        text = text.replace(spelling, sound)
    text = re.sub(r"[ey]", "i", text).replace("o", "u")
    return squeeze(re.sub(f"[^{ALL_SOUNDS}]", "", text))


def sound_of(words: str) -> str:
    """How several words sound together."""
    return squeeze("".join(map(sounds, words.split())))


REPEATED = re.compile(r"([aiu])[aiu]+|(.)\2+")


def squeeze(sound: str) -> str:
    """A run of vowels is one sound, and so is a doubled consonant."""
    return REPEATED.sub(r"\1\2", sound)


# What it costs to take one sound for another; anything else costs UNLIKE.
NEAR = """
    sz .4  sS .4  sT .4  zT .4  zJ .5  zd .6  CJ .4  CS .4  SJ .5  Ct .6  dt .4  dT .4  tT .4  dJ .6
    kg .4  kh .6  gh .6  bp .3  fv .3  bv .4  pf .5  bf .6  vw .3  fw .5  mn .5  lr .6
    ai .3  au .2  iu .3  iy .1  uw .1
""".split()
EASILY_LOST = {"a": 0.25, "i": 0.25, "u": 0.25, "h": 0.35, "w": 0.4, "y": 0.4, "r": 0.5}
ALL_SOUNDS = "abdfghiklmnprstuvwyzSCJT"
DROP = {sound: EASILY_LOST.get(sound, 1.0) for sound in ALL_SOUNDS}
UNLIKE = 1.2
CHANGE = {one: {other: 0.0 if one == other else UNLIKE for other in ALL_SOUNDS} for one in ALL_SOUNDS}
for (one, other), cost in zip(NEAR[::2], NEAR[1::2]):
    CHANGE[one][other] = CHANGE[other][one] = float(cost)
CHEAPEST_CHANGE, CHEAPEST_DROP = 0.3, 0.5  # of the strong consonants in the lists above
STRONG = "bdfgklmnprstvzSCJT"


def consonants(sound: str) -> int:
    """How many sounds carry the word."""
    return len(sound.translate(NO_VOWELS))


def distance(one: str, other: str, enough: float = 99.0) -> float:
    """How different two sounds are: the cheapest changes from one to the other (edit distance).

    Stops early when it is certain to be more than `enough`; the result is then some larger number.
    """
    above = [0.0]
    for sound in other:
        above.append(above[-1] + DROP[sound])
    for mine in one:
        change, drop = CHANGE[mine], DROP[mine]
        diagonal = above[0]
        left = diagonal + drop
        row = [left]
        for sound, up in zip(other, above[1:]):
            # Written out instead of min(), because this runs very often.
            left += DROP[sound]
            if up + drop < left:
                left = up + drop
            if diagonal + change[sound] < left:
                left = diagonal + change[sound]
            row.append(left)
            diagonal = up
        if min(row) > enough:
            return enough + 1
        above = row
    return above[-1]


# --- what to look for ---

class Index:
    """All phrases of one language and one user, prepared for searching."""

    def __init__(self, phrases: list[Phrase], common: frozenset[str], trusts_sound: bool):
        self.trusts_sound = trusts_sound  # otherwise sound alone only leads to suggestions
        self.ordinary = common
        self.fine = {spelling for phrase in phrases for spelling in phrase.fine}
        # "Mubarak" alone is right too, though it is only a part of a phrase.
        self.common = common | {part for spelling in self.fine for part in spelling.split()}
        self.known: dict[str, tuple[Phrase, bool]] = {}  # by letters, because word borders are unsure
        # The user's words come last, so they win over the list.
        for phrase in phrases:
            self.known |= {letters(spelling): (phrase, False) for spelling in phrase.maybe}
            self.known |= {letters(spelling): (phrase, True)
                           for spelling in (simple(phrase.text), *phrase.also, *phrase.heard) if letters(spelling)}
        self.listed = self.fine | {spelling for phrase in phrases for spelling in phrase.also + phrase.heard + phrase.maybe}
        self.longest = max((len(spelling) for spelling in [*self.known, *self.fine]), default=0) + 3
        self.sounds = {phrase: sounds_of(phrase) for phrase in phrases}
        self.targets = [(sound, phrase) for phrase in phrases if phrase.by_sound
                        for sound in self.sounds[phrase] if consonants(sound) >= MAYBE_CONSONANTS]
        self.lengths = np.array([consonants(sound) for sound, _ in self.targets])
        self.counts = np.array([count_sounds(sound) for sound, _ in self.targets], np.int16).reshape(-1, len(STRONG))
        self.nearest = lru_cache(20_000)(self._nearest)  # the server asks about the same words again and again

    def cost(self, words: str, phrase: Phrase) -> float:
        """How far some words are from one phrase, not divided by its length."""
        return min(distance(sound_of(words), sound) for sound in self.sounds[phrase])

    def is_cut_off(self, words: str, phrase: Phrase) -> bool:
        """Whether the last strong consonant is still to come: "asalam will like" has no m for "alaikum"."""
        heard = sound_of(words)
        whole = min(self.sounds[phrase], key=lambda sound: distance(heard, sound))
        mine, last = heard.translate(NOT_STRONG)[-1:], whole.translate(NOT_STRONG)[-1:]
        return bool(mine and last) and CHANGE[mine][last] >= UNLIKE

    def is_completed(self, words: list[str], phrase: Phrase) -> bool:
        """Whether the last word brings the missing end: "asalam will like" + "him", but not + "my" or "I'm"."""
        shorter, whole = " ".join(words[:-1]), " ".join(words)
        ends_alike = (sound_of(whole)[-1:] in VOWELS) == (sound_of(phrase.fine[0])[-1:] in VOWELS)
        return (len(words) > 1 and words[-1] not in FOLLOWERS and ends_alike
                and self.is_cut_off(shorter, phrase) and not self.is_cut_off(whole, phrase)
                and self.cost(whole, phrase) < self.cost(shorter, phrase))

    def _nearest(self, sound: str) -> tuple[Phrase, float, bool] | None:
        """The phrase that sounds most like this, how far it is per consonant, and whether it is the only one near."""
        size, limit = consonants(sound), MAYBE.get(min(strength(sound), MOST_STRENGTH))
        if size < MAYBE_CONSONANTS or limit is None or not self.targets:
            return None
        lengths = np.maximum(self.lengths, size)
        # Comparing two sounds is slow, so first count: how much must at least change to get the same consonants?
        extra = self.counts - count_sounds(sound)
        more, fewer = np.maximum(extra, 0).sum(axis=1), np.maximum(-extra, 0).sum(axis=1)
        least = (np.minimum(more, fewer) * CHEAPEST_CHANGE + np.abs(more - fewer) * CHEAPEST_DROP) / lengths
        best: dict[Phrase, float] = {}
        likely = np.flatnonzero(more + fewer <= 2 + size // 3)
        for index in likely[np.argsort(least[likely])]:
            # Only the nearest counts, and whatever is almost as near.
            enough = min([limit, *best.values()]) + CLEAR_LEAD
            if least[index] > enough:
                break
            target, phrase = self.targets[index]
            far = distance(sound, target, enough * lengths[index]) / lengths[index]
            best[phrase] = min(far, best.get(phrase, far))
        if not best:
            return None
        phrase = min(best, key=best.get)
        others = [far for other, far in best.items() if other.text != phrase.text]
        return phrase, float(best[phrase]), all(far - best[phrase] >= CLEAR_LEAD for far in others)


def sounds_of(phrase: Phrase) -> list[str]:
    """How a phrase and its known mishearings sound."""
    found = [sound_of(spelling) for spelling in phrase.fine + phrase.heard]
    # Many speakers drop an r at the end, and the recogniser then writes "Muzaffer" for "Muzaffar".
    found += [sound[:-1] for sound in found if sound[-2:-1] in tuple(VOWELS) and sound.endswith("r")]
    return list(dict.fromkeys(found))


def strength(sound: str) -> int:
    """How many consonants are hard to miss: h, w and y come and go."""
    return len(sound.translate(NOT_STRONG))


def count_sounds(sound: str) -> list[int]:
    """How often each strong consonant occurs."""
    return [sound.count(letter) for letter in STRONG]


def make(text: str, fine: list[str], also: list[str], heard: list[str], maybe: list[str], **more) -> Phrase:
    """A phrase from spellings as people write them."""
    lists = [tuple(filter(None, map(simple, spellings))) for spellings in ([text, *fine], also, heard, maybe)]
    return Phrase(text, *lists, **more)


@lru_cache(1)
def read_phrases() -> dict[str, list[Phrase]]:
    """The built-in phrases of each language; the form of the file is explained in it."""
    phrases: dict[str, list[Phrase]] = {language: [] for language in LANGUAGES}
    language = ""
    for number, line in enumerate(PHRASES.read_text(encoding="utf-8").splitlines(), 1):
        line = line.split("#")[0].strip()
        if not line:
            continue
        if line.startswith("["):
            language = line.strip("[]")
            continue
        text, *notes = [part.strip() for part in line.split("|")]
        by_sound = "exact" not in notes
        spellings = {"fine": [], "also": [], "heard": [], "maybe": []}
        for note in filter(lambda note: note != "exact", notes):
            kind, _, values = note.partition(":")
            if kind not in spellings:
                raise ValueError(f"{PHRASES.name}, line {number}: {kind!r} is not one of {', '.join(spellings)}")
            spellings[kind] = [value.strip() for value in values.split(",")]
        phrases[language].append(make(text, **spellings, by_sound=by_sound))
    return phrases


@lru_cache(1)
def read_common_words() -> dict[str, frozenset[str]]:
    """Ordinary words of each language: one line per language, the code first."""
    lines = [line.split() for line in COMMON_WORDS.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    return {language: frozenset(words) for language, *words in lines}


@lru_cache(8)
def prepare(language: str, own_words: tuple[tuple[str, tuple[str, ...]], ...]) -> Index:
    """Everything to look for. Kept, because the same user asks many times during a recording."""
    common = read_common_words().get(language, frozenset())
    phrases = list(read_phrases().get(language, []))
    for text, heard in own_words:
        # The user may have corrected "their" to "there" once; that must not change every "their".
        ordinary = [spelling for spelling in heard if is_ordinary(spelling, common)]
        clear = [spelling for spelling in heard if spelling not in ordinary]
        phrases.append(make(text, [], [], clear, ordinary, reason="own_word"))
    # Arabic script leaves out short vowels, so different words look as if they sound the same.
    return Index(phrases, common, trusts_sound=language == "en")


def is_ordinary(spelling: str, common: frozenset[str]) -> bool:
    """Whether people may also say and mean this. Three ordinary words that make no name are rare enough."""
    words = simple(spelling).split()
    return len(words) < 3 and common.issuperset(words)


# --- searching ---

def find(words: list[Heard], language: str, own_words: list[OwnWord]) -> list[Fix]:
    """Phrases and own words that were written wrongly, in the order of the text."""
    index = prepare(language, tuple((word.text, tuple(word.heard)) for word in own_words))
    texts = [word.text for word in words]
    fixes, taken = [], set()
    for match in sorted(matches(texts, index), key=rank):
        places = set(range(match.start, match.stop))
        if places & taken:
            continue
        taken |= places
        if match.phrase:
            text = with_marks(match.phrase.text, texts[match.start], texts[match.stop - 1])
            fixes.append(Fix(match.start, match.stop, text, match.is_sure, match.phrase.reason))
    return sorted(fixes, key=lambda fix: fix.start)


def rank(match: Match) -> tuple[bool, float]:
    """Sure ones first, then the nearest. More words win if they are about as near: they explain more."""
    return not match.is_sure, match.distance - 0.03 * (match.stop - match.start)


def matches(texts: list[str], index: Index) -> Iterator[Match]:
    """Every place that is or may be a phrase; they may overlap."""
    pieces = [core(text) for text in texts]
    rare = [bool(piece) and piece not in index.common and not re.search(r"\d", piece) for piece in pieces]
    for start, first in enumerate(pieces):
        joined = ""
        for stop in range(start + 1, min(start + MOST_WORDS, len(pieces)) + 1):
            if not first or pieces[stop - 1].isdigit():
                break
            joined += pieces[stop - 1]
            if len(joined) > index.longest:
                break
            if pieces[stop - 1]:
                match = judge(start, stop, joined, pieces, any(rare[start:stop]), index)
                if match and (match.phrase is None or is_tight(match, texts, pieces, index)):
                    match = with_its_end(match, texts, pieces, index)
                    if match:
                        yield match
            if stop < len(texts) and is_new_sentence(texts[stop - 1], texts[stop]):
                break


def is_tight(match: Match, texts: list[str], pieces: list[str], index: Index) -> bool:
    """Whether every word at the edges belongs to the phrase: "al hamdulillah I" must not swallow the "I"."""
    words = pieces[match.start:match.stop]
    if " ".join(filter(None, words)) in index.listed:
        return True
    cost = index.cost(" ".join(words), match.phrase)
    has_pause = len(words) > 1 and ends_with_mark(texts[match.stop - 2])
    brings_the_end = not has_pause and index.is_completed(words, match.phrase)
    if len(words) > 1 and words[-1] in index.ordinary and not brings_the_end:
        if index.is_cut_off(" ".join(words[:-1]), match.phrase) and not index.is_cut_off(" ".join(words), match.phrase):
            return False  # "asalam will like my": the m is there, but "my" is no end of "alaikum"
    for first in range(len(words)):
        for last in range(first + 1, len(words) + 1):
            inner = " ".join(filter(None, words[first:last]))
            left_out = len(words) - (last - first)
            if not left_out or not inner:
                continue
            others = words[:first] + words[last:]
            if inner in index.listed and index.ordinary.issuperset(filter(None, others)):
                return False  # "Jazakallah here" is a listed phrase and an ordinary word
            near = index.nearest(sound_of(inner)) if index.ordinary.issuperset(filter(None, others)) else None
            if near and near[0] != match.phrase and near[1] <= match.distance:
                return False  # "of Iqbel it" is Iqbal and two ordinary words, not Iqbaliyat
            is_without_end = (first, last) == (0, len(words) - 1)
            worth = 0 if brings_the_end and is_without_end else WORTH_A_WORD * left_out
            if index.cost(inner, match.phrase) < cost + worth:
                return False
    return True


def with_its_end(match: Match, texts: list[str], pieces: list[str], index: Index) -> Match | None:
    """Do not surely replace a part of a phrase, because the rest would stay behind as a scrap."""
    words = pieces[match.start:match.stop]
    if match.phrase is None or "".join(words) in index.known:
        return match
    if words[-1] in FOLLOWERS and len(words) > 1:
        return replace(match, is_sure=False)
    if ends_with_mark(texts[match.stop - 1]) or not index.is_cut_off(" ".join(words), match.phrase):
        return match
    if match.stop == len(texts):
        return None  # the end may be the next word, and a fix that is sent now would be in its way
    return replace(match, is_sure=False)


def judge(start: int, stop: int, joined: str, pieces: list[str], is_rare: bool, index: Index) -> Match | None:
    """What one group of words is. A match without a phrase means: this is right, leave it."""
    words = " ".join(filter(None, pieces[start:stop]))
    if words in index.fine:
        return Match(start, stop, None, True, 0.0)
    if joined in index.known and (is_rare or words in index.listed):  # "as if" is not the name Asif
        phrase, is_sure = index.known[joined]
        return Match(start, stop, phrase, is_sure, 0.0)
    if not is_rare or stop - start > MOST_WORDS_BY_SOUND:
        return None
    sound = sound_of(words)
    near = index.nearest(sound)
    if not near:
        return None
    phrase, far, is_only_one = near
    strong = min(strength(sound), MOST_STRENGTH)
    # The list was checked against a lot of text, the user's words were not: "Noman" would replace every "Newman".
    is_long_enough = strong >= 4 or far == 0
    # The same with an ordinary word at the edge: "embree in" is not surely Ambreen.
    has_strange_edges = not index.ordinary & {pieces[start], pieces[stop - 1]}
    is_safe = phrase.reason != "own_word" or is_long_enough and has_strange_edges
    if index.trusts_sound and is_only_one and is_safe and far <= SURE.get(strong, -1):
        return Match(start, stop, phrase, True, far)
    if far <= MAYBE.get(strong, -1):
        return Match(start, stop, phrase, False, far)
    return None


SENTENCE_END = re.compile(r"[.?!؟۔]\W*$")
MARK_AT_END = re.compile(r"[.,;:?!،؛؟۔]\W*$")
ENDING = re.compile(r"(['’]s)?([^\w]*)$")


def is_new_sentence(word: str, following: str) -> bool:
    """Whether a sentence ends between two words. The recogniser also puts full stops inside strange phrases."""
    return bool(SENTENCE_END.search(word)) and not following[:1].islower()


def ends_with_mark(word: str) -> bool:
    """Whether the recogniser heard a pause after a word."""
    return bool(MARK_AT_END.search(word))


def without_ending(word: str) -> tuple[str, str]:
    """A word and what stays behind it when it is replaced: 's and marks."""
    ending = ENDING.search(word).group()
    return word[:len(word) - len(ending)], ending


@lru_cache(20_000)
def core(word: str) -> str:
    """The letters that count when a word is compared."""
    return letters(without_ending(word)[0])


def with_marks(text: str, first: str, last: str) -> str:
    """Put the marks around the replaced words around the new text, and keep a capital."""
    before = re.match(r"\W*", first).group() if letters(first) else ""
    if first[len(before):][:1].isupper():
        text = text[:1].upper() + text[1:]
    return before + text + without_ending(last)[1]
