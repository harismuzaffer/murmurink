"""Find slips of the tongue: words said twice by accident, and corrections such as "on Monday, no, on Tuesday".

Removing a word that was meant is much worse than leaving a slip, and many repeats are meant ("very very good",
"شيئا فشيئا", "آہستہ آہستہ"). Tone hardly tells the two apart, but grammar does: nobody ends a thought on "the" or
"because", so a speaker who says such a word twice was starting again. Only those repeats are sure.
The recogniser itself already leaves out many repeats; the measurements are in docs/tickets/F2.md.
"""
import re
from collections.abc import Iterator
from dataclasses import dataclass

from khatt.fixes import Fix, Heard
from khatt.fixes.phrases import letters, read_common_words

LONGEST_PHRASE = 6  # words
LONGEST_CORRECTED = 4  # words that a correction may take back
SHORTEST_CUT = 3  # letters; less than that starts too many words
PAUSE = 0.25  # seconds; sets off a "no" that corrects from one that belongs to the sentence

LATE_START = 5.0  # seconds; a list that starts later is only the last part of a recording

END_MARKS = ".؟?!۔"
QUOTES = "\"«»()“”‘[]"
MARKS = END_MARKS + QUOTES + ",،؛;:…'’-–"
HARAKAT = re.compile("[\u064e-\u0652\u0670\u0640]")  # not tanwin: "إذاً" is another word than "إذا"


def words_of(text: str) -> frozenset[str]:
    """The words of a list written as one text."""
    return frozenset(text.split())


@dataclass(frozen=True)
class Rules:
    """What may and may not be said twice in one language. All words are in their plain form."""

    unfinished: frozenset[str]  # a thought cannot end here, so saying it twice is always a slip
    doubtful: frozenset[str]  # twice is mostly a slip, but can be right: "what it is is a test"
    any_word_doubtful: bool  # the same for all other words, except `meant`
    meant: frozenset[str]  # often doubled on purpose
    linking: frozenset[str]  # "again and again and again": a phrase that starts or ends so may be a chain
    asking: frozenset[str]  # "who are we, who are we": after these, a pronoun can end a thought
    pronouns: frozenset[str]
    markers: dict[str, str]  # words that announce a correction: "clear", or "pause" if they need one next to
    #                          them, or "pauses" if they need one on both sides
    openers: frozenset[str]  # a correction starts again at one of these: "on Monday, no, on Tuesday"
    closers: frozenset[str]  # the same for Urdu, where they follow: "پیر کو، نہیں، منگل کو"
    kinds: tuple[frozenset[str], ...]  # one replaces another of its kind: "Monday, no, Tuesday"


ENGLISH = Rules(
    unfinished=words_of("""the a an your our their its and but or because if of i we they
        i'm we're you're they're i've we've you've they've i'll we'll you'll they'll he'll she'll it'll
        i'd we'd they'd there's let's it's that's what's who's here's where's"""),
    doubtful=frozenset(),
    any_word_doubtful=True,
    meant=words_of("""very really so too much many more most long far big little old good bad never ever no yes yeah yep
        yup okay ok right well oh ah aah ooh ha haha hey hi hello bye there now please wait stop go come run look listen
        help easy quick quickly slowly nice great fine sorry thanks sure hot cold deep high low wide small tiny
        had that her night knock blah bla la na da ta cha pom tut hip chop tick ding beep boo choo woo doo
        again etc same half fifty-fifty out up down on again's mama papa dada baby daddy mommy mummy
        zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy
        eighty ninety hundred thousand million billion trillion double triple point"""),
    linking=words_of("and or after by to upon of on in within over for more less but step day"),
    asking=words_of("""am are is was were do does did can could shall should will would have has had may might must
        and or than as like not don't can't aren't won't here there where how what who whom"""),
    pronouns=words_of("i we they"),
    markers={"no": "pause", "sorry": "pause", "no no": "pause", "no wait": "clear", "no sorry": "clear",
             "i mean": "clear", "i meant": "clear", "no i mean": "clear", "sorry i mean": "clear",
             "i'm sorry": "clear", "or rather": "clear"},
    openers=words_of("""on in at to for from with by of the a an my your his her our their this next last about before
        after until"""),
    closers=frozenset(),
    kinds=(words_of("monday tuesday wednesday thursday friday saturday sunday"),
           words_of("january february march april may june july august september october november december"),
           words_of("yesterday today tonight tomorrow")),
)
ARABIC = Rules(
    unfinished=words_of("""في على إلى الى عن أن التي الذي الذين اللي اللى لأن لقد ثم لكن ولكن إذا اذا عند هل أو لن قد
        عشان علشان لما"""),
    doubtful=words_of("من مع إن ان كان كانت هذا هذه أنا انا نحن كل بعض كما حتى يعني احنا إحنا ده دي زي"),
    any_word_doubtful=False,
    meant=frozenset(),
    linking=words_of("ثم أو لكن ولكن بعد"),
    asking=frozenset(),
    pronouns=frozenset(),
    markers={"لا": "pauses", "لا لا": "pauses", "أقصد": "clear", "اقصد": "clear", "قصدي": "clear", "أعني": "clear",
             "اعني": "clear", "عفوا": "clear", "عفواً": "clear",
             "عذرا": "clear", "عذراً": "clear", "آسف": "pause", "اسف": "pause", "لا أقصد": "clear",
             "لا اقصد": "clear", "لا قصدي": "clear", "لا عفوا": "clear", "لا آسف": "clear", "أو بالأحرى": "clear"},
    openers=words_of("في على إلى الى من عن مع يوم شهر سنة عام الساعة قبل بعد هذا هذه"),
    closers=frozenset(),
    kinds=(words_of("الاثنين الإثنين الثلاثاء الأربعاء الاربعاء الخميس الجمعة السبت الأحد الاحد"),
           words_of("يناير فبراير مارس أبريل ابريل مايو يونيو يوليو أغسطس اغسطس سبتمبر أكتوبر اكتوبر نوفمبر ديسمبر"),
           words_of("أمس امس اليوم غدا غداً")),
)
URDU = Rules(
    unfinished=words_of("کہ نے اور لیکن مگر اگر یا کیونکہ مجھے چونکہ تاکہ"),
    doubtful=words_of("کو کا کے کی سے پر یہ وہ اس ان ہم آپ اب پھر میرے میرا میری ہے ہیں مطلب یعنی"),
    any_word_doubtful=False,
    meant=frozenset(),
    linking=words_of("اور یا لیکن مگر سے"),
    asking=frozenset(),
    pronouns=frozenset(),
    markers={"نہیں": "pauses", "نہیں نہیں": "pauses", "میرا مطلب": "clear", "میرا مطلب ہے": "clear",
             "نہیں میرا مطلب": "clear", "نہیں میرا مطلب ہے": "clear", "سوری": "clear", "معاف کیجیے": "clear",
             "معاف کیجئے": "clear", "معاف کیجیے گا": "clear", "معاف کیجئے گا": "clear", "معذرت": "clear"},
    openers=frozenset(),
    closers=words_of("کو میں سے پر کا کے کی نے تک بجے"),
    kinds=(words_of("پیر سوموار منگل بدھ جمعرات جمعہ ہفتہ ہفتے اتوار"),
           words_of("جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر")),
)
RULES = {"en": ENGLISH, "ar": ARABIC, "ur": URDU}

WORSHIP = words_of("""god lord allah jesus christ amen hallelujah alleluia holy glory praise pray subhanallah
    alhamdulillah""")
DIGITS = re.compile(r"[\d٠-٩۰-۹]+([:.,٫][\d٠-٩۰-۹]+)*")
CHAIN_STARTS = words_of("from من")
ARABIC_CNN = words_of("سي سى السي السى")  # "سي إن إن" is the name of a broadcaster


@dataclass
class Word:
    """A word that still stands after the slips before it are gone."""

    index: int  # its place in the list
    plain: str  # as in the rules: without marks and harakat, in small letters
    text: str
    is_fixed: bool = False  # part of a fix already, so no other fix may replace it

    @property
    def mark(self) -> str:
        """The punctuation after the word."""
        return self.text[len(self.text.rstrip(MARKS)):]


@dataclass(frozen=True)
class Found:
    """A fix, and how many words had to be heard to be certain of it."""

    needs: int
    fix: Fix


def find(words: list[Heard], language: str) -> list[Fix]:
    """The slips in these words, in order.

    A list that grew by more words gives the same fixes again, and perhaps more: nothing is taken back.
    """
    rules = RULES.get(language)
    if rules is None:
        return []
    spoken = [Word(index, plain(word.text), word.text) for index, word in enumerate(words)]
    is_part = bool(words) and words[0].start > LATE_START
    found = [*repeats(spoken, rules, is_part), *cut_words(spoken, language), *corrections(spoken, words, rules)]
    fixes: list[Fix] = []
    # Where two overlap, the one that was known first stays: it may be on the page already.
    for candidate in sorted(found, key=lambda one: (one.needs, one.fix.start)):
        if all(candidate.fix.stop <= fix.start or fix.stop <= candidate.fix.start for fix in fixes):
            fixes.append(candidate.fix)
    return sorted(fixes, key=lambda fix: fix.start)


def plain(text: str) -> str:
    """A word as it is compared."""
    return HARAKAT.sub("", text).replace("’", "'").strip(MARKS).lower()


def repeats(spoken: list[Word], rules: Rules, is_part: bool) -> Iterator[Found]:
    """Words and short phrases that are said twice in a row."""
    kept: list[Word] = []
    for word in spoken:
        kept.append(word)
        following = spoken[word.index + 1] if word.index + 1 < len(spoken) else None
        for length in range(1, LONGEST_PHRASE + 1):
            first, second = kept[-2 * length:-length], kept[-length:]
            if len(first) < length or not same_words(first, second):
                continue
            before = kept[-2 * length - 1] if len(kept) > 2 * length else None
            if before is None and is_part:
                continue  # the word that shows it was meant may be missing; the server judged it before, with that word
            certainty = judge(first, second, before, following, rules)
            if certainty is None:
                continue
            is_sure, needs_following = certainty
            fix = join(first, second, is_sure)
            if fix:
                yield Found(word.index + 1 + needs_following, fix)
                del kept[-length:]
                break


def same_words(first: list[Word], second: list[Word]) -> bool:
    """Whether two phrases are the same. Harakat count: "مَن مِن" are two words."""
    return all(one.plain == other.plain and one.text.strip(MARKS).lower() == other.text.strip(MARKS).lower()
               for one, other in zip(first, second))


def judge(first: list[Word], second: list[Word], before: Word | None, following: Word | None,
          rules: Rules) -> tuple[bool, bool] | None:
    """Whether a repeat is a sure slip, and whether the word after it was needed to tell; None if it may be meant."""
    if any(not word.plain or set(word.text) & set(QUOTES) for word in first + second):
        return None  # a lone sign, or words that are talked about: they say "and," and mean
    if any(word.mark for word in first[:-1] + second[:-1]):
        return None
    if any(mark in END_MARKS for mark in first[-1].mark + second[-1].mark):
        return None  # "I said the. The end": two sentences
    last = first[-1].plain
    if len(first) == 1:
        if before and before.plain in ARABIC_CNN:
            return None
        if last in rules.pronouns and before and before.plain in rules.asking:
            return None  # "my brother and I, I think"
        if last in rules.unfinished and first[0].text.strip(MARKS) != "A":  # "vitamin A a day"
            return True, False
        if not (last in rules.doubtful or rules.any_word_doubtful and is_ordinary(first[0], rules)):
            return None
    else:
        if len({word.plain for word in first}) < len(first) and len(first) == 2:
            return None  # "no no no no"
        if following is None or following.plain == first[0].plain:
            return None  # "from house to house to house"
        if before and before.plain in CHAIN_STARTS:
            return None  # "من وجهة إلى وجهة إلى أخرى"
        if before and before.plain == last:
            return None  # "حي على الصلاة حي على الصلاة حي على الفلاح": the repeat began earlier, and was meant
        asks = last in rules.pronouns and first[-2].plain in rules.asking
        nests = "of" in [word.plain for word in first[1:]]  # "the best of the best of the class"
        # With a comma between them it may be a line of a song: "اکھیاں نے، اکھیاں نے ماریا".
        if last in rules.unfinished - rules.linking and not asks and not nests and not first[-1].mark:
            return True, True
        if first[0].plain in rules.linking or last in rules.linking:
            return None
        if not (last in rules.doubtful or rules.any_word_doubtful):
            return None
        if all(word.plain in rules.meant or DIGITS.fullmatch(word.plain) for word in first):
            return None  # "bye bye", "five six five six"
        if all(word.text[0].isupper() for word in first) or WORSHIP & {word.plain for word in first}:
            return None  # "New York New York"
    # From here on only a suggestion, and only inside a sentence: at its end, and three times, is emphasis or a song.
    if first[-1].mark or second[-1].mark or following is None or following.plain == first[0].plain:
        return None
    if before and before.plain == last:
        return None
    if second[0].text[0].isupper() and not first[0].text[0].isupper():
        return None  # the recogniser heard a new sentence: "somewhere to come in In fact"
    return False, True


def is_ordinary(word: Word, rules: Rules) -> bool:
    """Not a name, a number, a single letter or a word that is often doubled on purpose."""
    return (len(word.plain) > 1 and word.plain.replace("'", "").isalpha() and word.plain not in rules.meant
            and (word.index == 0 or word.text[0].islower()))


def join(first: list[Word], second: list[Word], is_sure: bool) -> Fix | None:
    """Keep the first copy, which has the capital letter, with the punctuation of the second."""
    if not first[-1].mark and not second[-1].mark:
        if second[-1].index - second[0].index != len(second) - 1 or any(word.is_fixed for word in second):
            return None  # a fix inside it came first
        return Fix(second[0].index, second[-1].index + 1, "", is_sure, "slip")
    if second[-1].index - first[0].index != 2 * len(first) - 1 or any(word.is_fixed for word in first + second):
        return None
    bare = first[-1].text[:len(first[-1].text) - len(first[-1].mark)]
    first[-1].text = bare + second[-1].mark
    for word in first:
        word.is_fixed = True
    return Fix(first[0].index, second[-1].index + 1, " ".join(word.text for word in first), is_sure, "slip")


def cut_words(spoken: list[Word], language: str) -> Iterator[Found]:
    """A word that broke off and was started again: "tomor tomorrow". Only suggested: it may be a rare word."""
    common = read_common_words().get(language, frozenset())
    for cut, whole in zip(spoken, spoken[1:]):
        if (len(cut.plain) >= SHORTEST_CUT and whole.plain != cut.plain and whole.plain.startswith(cut.plain)
                and not has_end(cut) and (cut.index == 0 or not cut.text[0].isupper())  # "Cath Catherine"
                and letters(cut.plain) not in common and letters(whole.plain) in common):
            yield Found(whole.index + 1, take_back(spoken, cut.index, whole.index))


def corrections(spoken: list[Word], words: list[Heard], rules: Rules) -> Iterator[Found]:
    """What a speaker takes back with a word such as "no" or "I mean". Never sure: "no" has too many uses."""
    for start in range(1, len(spoken)):
        for length in (4, 3, 2, 1):
            stop = start + length
            marker = " ".join(word.plain for word in spoken[start:stop])
            if stop < len(spoken) and marker in rules.markers:
                if stands_apart(spoken, words, start, stop, rules.markers[marker]):
                    yield from replaced(spoken, start, stop, rules)
                break


def stands_apart(spoken: list[Word], words: list[Heard], start: int, stop: int, need: str) -> bool:
    """Whether the pauses around a marker show that it is one. The recogniser writes some of them as commas."""
    if "?" in spoken[start - 1].mark or "؟" in spoken[start - 1].mark:
        return False  # "On Monday? No, on Tuesday": an answer
    before, after = (bool(spoken[i].mark) or words[i + 1].start - words[i].end >= PAUSE for i in (start - 1, stop - 1))
    return {"clear": True, "pause": before or after, "pauses": before and after}[need]


def replaced(spoken: list[Word], start: int, stop: int, rules: Rules) -> Iterator[Found]:
    """The words before a marker (from `start` up to `stop`) that the words after it replace."""
    new = spoken[stop]
    following = spoken[stop + 1] if stop + 1 < len(spoken) else None
    if following is None:
        return
    # "on Monday, no, on Tuesday"
    if new.plain in rules.openers:
        for first in range(start - 1, max(-1, start - 1 - LONGEST_CORRECTED), -1):
            if first < start - 1 and has_end(spoken[first]):
                return
            if spoken[first].plain == new.plain:
                yield Found(stop + 2, take_back(spoken, first, stop))
                return
    old = spoken[start - 1]
    # "پیر کو، نہیں، منگل کو"
    if old.plain in rules.closers and following.plain == old.plain and start >= 2:
        if spoken[start - 2].plain != new.plain and not has_end(spoken[start - 2]):
            yield Found(stop + 2, take_back(spoken, start - 2, stop))
        return
    # "Monday, no, Tuesday"
    if any(old.plain in kind and new.plain in kind for kind in rules.kinds) and old.plain != new.plain:
        yield Found(stop + 2, take_back(spoken, start - 1, stop))
    elif DIGITS.fullmatch(old.plain) and DIGITS.fullmatch(new.plain) and old.plain != new.plain:
        yield Found(stop + 2, take_back(spoken, start - 1, stop))


def has_end(word: Word) -> bool:
    """Whether a sentence ends after this word."""
    return any(mark in END_MARKS for mark in word.mark)


def take_back(spoken: list[Word], first: int, stop: int) -> Fix:
    """Remove the words from `first` up to `stop`, and keep a capital letter at the start of the sentence."""
    old, new = spoken[first].text, spoken[stop].text
    if old[:1].isupper() and new[:1].islower():
        return Fix(first, stop + 1, new[0].upper() + new[1:], False, "slip")
    return Fix(first, stop, "", False, "slip")
