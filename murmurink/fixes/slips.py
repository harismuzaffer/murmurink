"""Find slips of the tongue: words said twice by accident, and corrections such as "on Monday, no, on Tuesday".

Removing a word that was meant is much worse than leaving a slip, and many repeats are meant ("very very good",
"شيئا فشيئا", "آہستہ آہستہ"). Tone hardly tells the two apart, but two other things do. Grammar: nobody ends a thought on
"the" or "because", so a speaker who says such a word twice was starting again. And how it goes on: somebody who starts a
sentence, starts it again and then goes further without a full stop or comma has corrected himself ("I want to go I want
to go home"), while a refrain or an emphasis is set off by marks. Only those repeats are sure.
The recogniser itself already leaves out many repeats; the measurements are in docs/tickets/F2.md and C2.md.
"""
import re
from collections.abc import Iterator
from dataclasses import dataclass

from murmurink.fixes import Fix, Heard
from murmurink.fixes.phrases import letters, read_common_words

LONGEST_PHRASE = 8  # words
LONGEST_TAIL = 2  # words that a speaker drops when he goes on differently: "I went to the, I went home"
LONGEST_CORRECTED = 4  # words that a correction may take back
LONG_PHRASE = 4  # words; so many in the same order are no list, even with a comma among them
SHORTEST_CUT = 3  # letters; less than that starts too many words
PAUSE = 0.25  # seconds; sets off a "no" that corrects from one that belongs to the sentence

RESTART_PAUSE = 0.5  # seconds; the times of short words end early, so 0.3 between two words is normal
LATE_START = 5.0  # seconds; a list that starts later is only the last part of a recording

COMMAS = ",،"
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
    leading: frozenset[str]  # something must follow: "I went to. I went to the market" is a slip in spite of the full stop
    stranded: frozenset[str]  # except after these: "I don't want to. I don't want to go"
    dangling: frozenset[str]  # a sentence can end here ("Yes, it was."), but hardly without a mark
    joining: frozenset[str]  # a new clause starts after these
    numbers: frozenset[str]  # "five zero one five zero one two" is a telephone number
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
        again etc same half fifty-fifty out up down on again's mama papa dada baby daddy mommy mummy"""),
    linking=words_of("and or after by to upon of on in within over for more less but step day"),
    asking=words_of("""am are is was were do does did can could shall should will would have has had may might must
        and or than as like not don't can't aren't won't here there where how what who whom"""),
    pronouns=words_of("i we they"),
    leading=words_of("""the a an my your our their its to of i'm we're you're they're i've we've you've they've i'll we'll
        you'll they'll he'll she'll it'll i'd we'd they'd there's let's"""),
    stranded=words_of("""want wants wanted have has had need needs needed going go used like liked love able got supposed how
        try tried trying ought hope happy glad ready plan meant allowed refuse where nice listen talk look"""),
    dangling=words_of("""to of at for with from into about is are was were am be been has will would could should must
        might my his her very just not don't didn't can't won't isn't wasn't couldn't wouldn't"""),
    joining=words_of("and but or because if so then that when"),
    numbers=words_of("""zero one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty sixty seventy
        eighty ninety hundred thousand million billion trillion double triple point"""),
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
    leading=words_of("في على إلى الى عن التي الذي الذين اللي اللى لقد هل لن"),
    stranded=frozenset(),
    dangling=words_of("من مع إن ان أن كان كانت هذا هذه لم ما بين حتى"),
    joining=words_of("و أو لكن ولكن لأن إذا اذا ثم أن إن ان"),
    numbers=words_of("""صفر واحد اثنان اثنين إثنين ثلاثة ثلاث أربعة اربعة أربع خمسة خمس ستة ست سبعة سبع ثمانية ثمان تسعة تسع
        عشرة عشر عشرون عشرين ثلاثون ثلاثين أربعون أربعين خمسون خمسين ستون ستين سبعون سبعين ثمانون ثمانين تسعون تسعين
        مئة مائة ألف الف مليون"""),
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
    leading=frozenset(),  # these words follow the noun: "اس نے، اس کے"
    stranded=frozenset(),
    dangling=words_of("کو کا کے کی سے پر میں"),
    joining=words_of("کہ اور لیکن مگر اگر یا کیونکہ تو پھر"),
    numbers=words_of("""صفر زیرو ایک دو تین چار پانچ چھ چھے سات آٹھ نو دس گیارہ بارہ تیرہ چودہ پندرہ سولہ سترہ اٹھارہ انیس بیس
        تیس چالیس پچاس ساٹھ ستر اسی نوے سو ہزار لاکھ کروڑ ڈبل ٹرپل"""),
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
    alhamdulillah الله اللهم سبحان والله بالله لله رب ربي ربنا ربكما آمين اللہ اللّٰہ رب آمین مولا""")
CALLS = words_of("يا اے o oh")  # "يا رب العالمين يا رب العالمين ارحمنا"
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
    found = [*repeats(spoken, words, rules, is_part), *cut_words(spoken, language), *corrections(spoken, words, rules)]
    fixes: list[Fix] = []
    # Where two overlap, the one that was known first stays: it may be on the page already.
    for candidate in sorted(found, key=lambda one: (one.needs, one.fix.start)):
        if all(candidate.fix.stop <= fix.start or fix.stop <= candidate.fix.start for fix in fixes):
            fixes.append(candidate.fix)
    return sorted(fixes, key=lambda fix: fix.start)


def plain(text: str) -> str:
    """A word as it is compared."""
    return HARAKAT.sub("", text).replace("’", "'").strip(MARKS).lower()


def repeats(spoken: list[Word], words: list[Heard], rules: Rules, is_part: bool) -> Iterator[Found]:
    """Words and phrases that are said twice in a row, and starts that go on differently the second time."""
    kept: list[Word] = []
    for word in spoken:
        kept.append(word)
        following = spoken[word.index + 1] if word.index + 1 < len(spoken) else None
        found = repeated_word(kept, following, rules, is_part) or repeated_phrase(kept, words, following, rules, is_part)
        if not found and following:
            found = other_way_on(kept, words, following, rules, is_part)
        if found:
            fix, removed, needs_following = found
            yield Found(word.index + 1 + needs_following, fix)
            del kept[-removed:]


def repeated_word(kept: list[Word], following: Word | None, rules: Rules, is_part: bool) -> tuple[Fix, int, bool] | None:
    """A fix if the last two words are the same, with how many words it removes and whether `following` was needed."""
    if len(kept) < 2 or not same_words(kept[-2:-1], kept[-1:]):
        return None
    before = kept[-3] if len(kept) > 2 else None
    if before is None and is_part:
        return None  # the word that shows it was meant may be missing; the server judged it before, with that word
    certainty = judge(kept[-2], kept[-1], before, following, rules)
    fix = certainty and join(kept[-2:-1], kept[-1:], certainty[0])
    return (fix, 1, certainty[1]) if fix else None


def repeated_phrase(kept: list[Word], words: list[Heard], following: Word | None, rules: Rules,
                    is_part: bool) -> tuple[Fix, int, bool] | None:
    """The same for a phrase that comes twice or more often at the end of `kept`."""
    if following is None:
        return None
    for length in range(2, min(LONGEST_PHRASE, len(kept) // 2) + 1):
        last = kept[-length:]
        if following.plain == last[0].plain:
            continue  # another copy may come: "from house to house to house"
        copies = 1
        while same_words(kept[-(copies + 1) * length:-copies * length], last):
            copies += 1
        start = len(kept) - copies * length
        if copies == 1 or start == 0 and is_part:
            continue
        said = [kept[at:at + length] for at in range(start, len(kept), length)]
        is_sure = judge_phrase(said, kept[max(0, start - 2):start], starts_clause(kept, start, words, rules), rules)
        fix = None if is_sure is None else join(said[0], [word for copy in said[1:] for word in copy], is_sure)
        if fix:
            return fix, (copies - 1) * length, True
    return None


def other_way_on(kept: list[Word], words: list[Heard], following: Word, rules: Rules,
                 is_part: bool) -> tuple[Fix, int, bool] | None:
    """A start that breaks off and goes on differently: "I went to the, I went to a market", "I want, I wanted to say"."""
    for tail in range(1, LONGEST_TAIL + 1):
        for length in range(1, min(LONGEST_PHRASE, (len(kept) - tail) // 2) + 1):
            start = len(kept) - 2 * length - tail
            first, dropped, second = kept[start:start + length], kept[start + length:-length], kept[-length:]
            if not same_words(first, second) or start == 0 and is_part or not starts_clause(kept, start, words, rules):
                continue
            is_sure = judge_other_way(first, dropped, second, following, rules)
            removed = dropped + second
            if is_sure is None or not are_together(removed):
                continue
            return Fix(removed[0].index, removed[-1].index + 1, "", is_sure, "slip"), len(removed), True
    return None


def starts_clause(kept: list[Word], start: int, words: list[Heard], rules: Rules) -> bool:
    """Whether a sentence or a part of one starts with this word of `kept`, as marks, pauses and "and" show."""
    if start == 0:
        return True
    before, first = kept[start - 1], kept[start]
    return (bool(before.mark) or before.plain in rules.joining
            or words[first.index].start - words[first.index - 1].end >= RESTART_PAUSE)


def same_words(first: list[Word], second: list[Word]) -> bool:
    """Whether two phrases are the same. Harakat count: "مَن مِن" are two words."""
    return len(first) == len(second) and all(
        one.plain == other.plain and one.text.strip(MARKS).lower() == other.text.strip(MARKS).lower()
        for one, other in zip(first, second))


def judge(first: Word, second: Word, before: Word | None, following: Word | None, rules: Rules) -> tuple[bool, bool] | None:
    """Whether a repeated word is a sure slip, and whether the word after it was needed to tell; None if it may be meant."""
    if not is_plain_speech([first, second]) or has_end(second):
        return None
    if has_end(first) and not (first.mark in (".", "...", "…") and second.text[0].islower() and following):
        return None  # "I said the. The end": two sentences; but "Famous singers. singers from" is one
    if before and before.plain in ARABIC_CNN:
        return None
    if first.plain in rules.pronouns and before and before.plain in rules.asking:
        return None  # "my brother and I, I think"
    if first.plain in rules.unfinished and first.text.strip(MARKS) != "A":  # "vitamin A a day"
        return True, has_end(first)
    if not (first.plain in rules.doubtful or rules.any_word_doubtful and is_ordinary(first, rules)):
        return None
    # From here on only a suggestion, and only inside a sentence: at its end, and three times, is emphasis or a song.
    if first.mark and not has_end(first) or second.mark or following is None or following.plain == first.plain:
        return None
    if before and before.plain == first.plain or is_new_sentence(first, second):
        return None
    return False, True


def judge_phrase(copies: list[list[Word]], earlier: list[Word], is_start: bool, rules: Rules) -> bool | None:
    """Whether a repeated phrase, after which the sentence goes on, is a sure slip; None if it may be meant.

    `earlier` are the two words before the first copy.
    """
    first, second = copies[0], copies[-1]
    plains = [word.plain for word in first]
    last, is_short = plains[-1], len(first) == 2
    if not is_plain_speech(sum(copies, [])) or has_end(second[-1]):
        return None
    inside = {mark for copy in copies for word in copy[:-1] for mark in word.mark}
    if inside and (len(first) < LONG_PHRASE or inside - set(COMMAS)):
        return None  # a list: "red, green, red, green"
    if len(set(plains)) == 1:
        return None  # "no no no no"
    if earlier and earlier[-1].plain in CHAIN_STARTS:
        return None  # "من وجهة إلى وجهة إلى أخرى"
    if last in rules.pronouns and plains[-2] in rules.asking:
        return None  # "who are we, who are we to judge"
    between = {mark for copy in copies[:-1] for mark in copy[-1].mark}
    if between - set(COMMAS + ".…۔"):
        return None  # "Do you want to? Do you want to go?"
    is_stop = bool(between - set(COMMAS))
    # The recogniser takes a pause for an end, but shows in two ways that it did not hear a new sentence.
    is_broken = is_stop and ("..." in first[-1].mark or "…" in between or second[0].text[0].islower())
    # "We tried and we tried and we failed", "day after day after day", "the best of the best of the class",
    # "four feet by four feet by six", "my brain or your brain or your teacher's"
    links = rules.linking & rules.joining
    is_chain = (last in links or is_short and last in rules.linking or "of" in plains[1:-1]
                or not is_start and bool(links & set(plains[1:]))
                or is_number(plains[0], rules) and last in rules.linking | rules.leading)
    needs_more = last in rules.unfinished | rules.leading and not is_chain
    # After a full stop: "I don't want to. I don't want to go", "World War I. World War I was long"
    can_end = is_stop and not is_broken and (last in rules.pronouns or last == "to" and plains[-2] in rules.stranded)
    ends_same = bool(earlier) and earlier[-1].plain == last
    began_earlier = [word.plain for word in earlier] == plains[-2:] or is_short and ends_same
    # With a comma between them two words may be a line of a song: "اکھیاں نے، اکھیاں نے ماریا".
    if needs_more and (not between or is_start or not is_short) and not can_end and not began_earlier:
        return True
    if ends_same:
        return None  # "حي على الصلاة حي على الصلاة حي على الفلاح": the repeat began earlier, and was meant
    hangs = last in rules.dangling and not is_chain
    if all(word in rules.meant or len(word) == 1 or is_number(word, rules) for word in plains):
        return None  # "bye bye", "five six five six"
    if plains[0] in CALLS or WORSHIP & set(plains) or all(word.text[0].isupper() for word in first):
        return None  # "New York New York"
    if is_broken and not second[-1].mark:
        # "I want to go. to go home": of the second copy it often misses the first word.
        return len(copies) == 2 and (not is_short or second[0].text[0].islower() and first[0].text[0].islower())
    if is_stop and is_short:
        return False if hangs and is_start else None  # "Thank you. Thank you very much"
    if is_chain and last in rules.linking | rules.unfinished | rules.leading or is_short and plains[0] in rules.linking:
        return None
    if second[-1].mark:
        return None  # it does not go on: "I know, I know, but"
    if between:
        # A refrain, or a slip where the recogniser took the pause for an end: "I want to go. I want to go home".
        return False if is_start else None
    if is_new_sentence(first[0], second[0]):
        return None
    if hangs and (is_start or not is_short):
        return True
    if not is_short and is_start:
        # Three times, or a word twice inside it ("day after day"), sounds like emphasis or a song.
        is_new = second[0].text[0].isupper() and second[0].plain.split("'")[0] != "i"
        return len(copies) == 2 and len(set(plains)) == len(plains) and not is_new
    if is_short and not (is_start or last in rules.doubtful or rules.any_word_doubtful):
        return None
    return False


def judge_other_way(first: list[Word], dropped: list[Word], second: list[Word], following: Word,
                    rules: Rules) -> bool | None:
    """Whether the dropped words after a start that is said again are a sure slip; None if both were meant."""
    if not is_plain_speech(first + dropped + second) or any(word.mark for word in first + dropped[:-1] + second):
        return None  # "I went to school, I went to work"
    end = dropped[-1]
    if following.plain == dropped[0].plain or set(end.mark) - set(COMMAS + ".…۔"):
        return None
    if len(first) > 1 and end.plain in rules.leading and end.text.strip(MARKS) != "A":  # "there's plan A, there's plan B"
        if end.plain not in ("to", "of"):
            return True
        # "Afraid of being afraid", "what I want to, I want now"; but "I went to, I went home" is a slip.
        return (first + dropped)[-2].plain not in rules.stranded if first[0].plain in rules.pronouns else None
    is_cut = len(dropped) == 1 and len(end.plain) >= SHORTEST_CUT and following.plain.startswith(end.plain)
    return False if is_cut and not has_end(end) else None


def is_plain_speech(words: list[Word]) -> bool:
    """No lone signs, and no words that are talked about: they say "and," and mean."""
    return all(word.plain and not set(word.text) & set(QUOTES) for word in words)


def is_new_sentence(first: Word, second: Word) -> bool:
    """Whether only the second copy has a capital letter: "somewhere to come in In fact"."""
    return second.text[0].isupper() and not first.text[0].isupper()


def are_together(words: list[Word]) -> bool:
    """Whether these words stand next to each other on the page, and no other fix replaces one of them."""
    return words[-1].index - words[0].index == len(words) - 1 and not any(word.is_fixed for word in words)


def is_number(word: str, rules: Rules) -> bool:
    return word in rules.numbers or bool(DIGITS.fullmatch(word))


def is_ordinary(word: Word, rules: Rules) -> bool:
    """Not a name, a number, a single letter or a word that is often doubled on purpose."""
    return (len(word.plain) > 1 and word.plain.replace("'", "").isalpha()
            and word.plain not in rules.meant | rules.numbers and (word.index == 0 or word.text[0].islower()))


def join(first: list[Word], second: list[Word], is_sure: bool) -> Fix | None:
    """Keep the first copy, which has the capital letter, with the punctuation of the last. `second` may hold two copies."""
    if not first[-1].mark and not second[-1].mark:
        if not are_together(second):
            return None  # a fix inside it came first
        return Fix(second[0].index, second[-1].index + 1, "", is_sure, "slip")
    if not are_together(first + second):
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
