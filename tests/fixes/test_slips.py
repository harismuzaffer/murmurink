"""Slips of the tongue: what is removed, and above all what must stay."""
import random

import pytest

from khatt.fixes import Heard
from khatt.fixes.slips import RULES, find


def heard(text: str, pauses: dict[int, float] | None = None) -> list[Heard]:
    """Words spoken evenly; `pauses` gives the silence after a word, by its place."""
    words, now = [], 0.0
    for index, word in enumerate(text.split()):
        words.append(Heard(word, now, now + 0.3))
        now += 0.3 + (pauses or {}).get(index, 0.02)
    return words


def corrected(words: list[Heard], fixes) -> str:
    """The text after all fixes."""
    texts = [word.text for word in words]
    for fix in reversed(fixes):
        texts[fix.start:fix.stop] = fix.text.split()
    return " ".join(texts)


SURE = [
    ("en", "We need the the report", "We need the report"),
    ("en", "The, the report is late", "The report is late"),
    ("en", "The the the report is late", "The report is late"),
    ("en", "I went to the I went to the shop", "I went to the shop"),
    ("en", "I'm I'm going home", "I'm going home"),
    ("en", "We left because because it rained", "We left because it rained"),
    ("ar", "الكتاب في في البيت", "الكتاب في البيت"),
    ("ar", "ذهبت إلى إلى السوق", "ذهبت إلى السوق"),
    ("ar", "المدير الذي المدير الذي جاء أمس", "المدير الذي جاء أمس"),
    ("ur", "میں نے کہا کہ کہ ہم آئیں گے", "میں نے کہا کہ ہم آئیں گے"),
    ("ur", "اس نے اس نے کتاب پڑھی", "اس نے کتاب پڑھی"),
]


@pytest.mark.parametrize("language, said, meant", SURE)
def test_obvious_slips_are_sure(language, said, meant):
    words = heard(said)
    fixes = find(words, language)
    assert corrected(words, fixes) == meant
    assert all(fix.is_sure and fix.reason == "slip" for fix in fixes)


SUGGESTED = [
    ("en", "you can press press the button", "you can press the button"),
    ("en", "I think we should I think we should wait", "I think we should wait"),
    ("en", "We meet on Monday, no, on Tuesday at noon", "We meet on Tuesday at noon"),
    ("en", "On Monday, no, on Tuesday we meet", "On Tuesday we meet"),
    ("en", "We went to the bank, I mean, to the school today", "We went to the school today"),
    ("en", "It costs 50, sorry, 60 dollars", "It costs 60 dollars"),
    ("en", "Come on Monday, sorry, Tuesday at noon", "Come on Tuesday at noon"),
    ("en", "We leave tomor tomorrow morning", "We leave tomorrow morning"),
    ("en", "Tomor tomorrow we leave", "Tomorrow we leave"),
    ("ar", "شربت من من الماء", "شربت من الماء"),
    ("ar", "الاجتماع يوم الاثنين، لا، يوم الثلاثاء في المكتب", "الاجتماع يوم الثلاثاء في المكتب"),
    ("ar", "نلتقي في المقهى أقصد في المطعم مساء", "نلتقي في المطعم مساء"),
    ("ar", "نلتقي في المقهى، عفواً، في المطعم مساء", "نلتقي في المطعم مساء"),
    ("ur", "ہمیں پیر کو، نہیں، منگل کو جانا ہے", "ہمیں منگل کو جانا ہے"),
    ("ur", "ہم دفتر میں میرا مطلب ہے گھر میں ہیں", "ہم گھر میں ہیں"),
]


@pytest.mark.parametrize("language, said, meant", SUGGESTED)
def test_what_may_be_a_slip_is_only_suggested(language, said, meant):
    words = heard(said)
    fixes = find(words, language)
    assert corrected(words, fixes) == meant
    assert not any(fix.is_sure for fix in fixes)


MEANT = {
    "en": """That is very very good|It was a long long time ago|Bye bye my friend|No no no I will not|No no that is wrong
        He had had a bad year|I think that that problem is solved|again and again and again we tried
        day after day after day it rained|We tried and we tried and we failed|My number is five five zero zero seven seven
        Call 55 55 12 12 now|from house to house to house they went|She sang la la la all day|Come in, come in, sit down
        Who are we, who are we to judge|Thank you. You are kind|My brother and I, I think, will come|Vitamin A a day|A, A, B, A, C
        the best of the best of the class|New York New York is a song|He said "and," and left|Yes yes of course
        There is no reason to stay on the bus|On Monday? No, on Tuesday|It is mine, not yours|I mean the red one
        The can candle is new|We read the then thenar notes|I saw Cath Catherine there
        God is great God is great they said|No, in the house there is nobody""",
    "ar": """هذا جيد جدا جدا اليوم|تعلمنا شيئا فشيئا كل يوم|سبحان الله سبحان الله الحمد لله|سبحان الله وبحمده سبحان الله العظيم
        حي على الصلاة حي على الصلاة حي على الفلاح حي على الفلاح|الله أكبر الله أكبر لا إله إلا الله
        لا إله إلا الله لا إله إلا الله محمد رسول الله|أشهد أن لا إله إلا الله أشهد أن لا إله إلا الله
        فبأي آلاء ربكما تكذبان فبأي آلاء ربكما تكذبان|كلا إذا دكت الأرض دكا دكا وجاء ربك والملك صفا صفا
        هيهات هيهات لما توعدون|قرأته كلمة كلمة حتى النهاية|لا لا أريد هذا|لم لم تخبرني بهذا|نعم نعم صحيح
        شاهدته على سي إن إن أمس|شاهدته على سي ان ان أمس|ما ما قلته صحيح|من بيت إلى بيت إلى بيت|رقمي خمسة خمسة صفر صفر
        نلتقي يوم الاثنين لا يوم الثلاثاء إن شاء الله|مَن مِن الطلاب حضر|إذاً إذا جاء فأخبرني""",
    "ur": """وہ آہستہ آہستہ چل رہا تھا|میں نے بار بار کہا تھا|ہم روز روز نہیں جاتے|گھر گھر میں خوشی ہے
        سب اپنے اپنے گھر گئے|ایک ایک کر کے آؤ|آپ نے کیا کیا دیکھا|کون کون آئے گا|جو جو آنا چاہے آئے|وہ کبھی کبھی آتا ہے
        جیسے جیسے وقت گزرا|کام کر کر کے تھک گیا|نہیں نہیں ایسا مت کہو|ہاں ہاں ٹھیک ہے|بہت بہت شکریہ آپ کا
        اس کام میں میں بھی ہوں|تو تو میرا دوست ہے|سبحان اللہ سبحان اللہ کیا بات ہے|ہم گھر میں نہیں دفتر میں ہیں
        تیری اکھیاں نے، اکھیاں نے ماریا
        دو دو چار ہوتے ہیں|صبح صبح چائے پی|رفتہ رفتہ سب بدل گیا""",
}


@pytest.mark.parametrize("language, said", [(language, line.strip()) for language, lines in MEANT.items()
                                            for line in lines.replace("\n", "|").split("|") if line.strip()])
def test_what_was_meant_stays(language, said):
    assert find(heard(said), language) == []


def test_a_pause_can_show_that_no_is_a_correction():
    said = "We meet on Monday no on Tuesday at noon"
    assert find(heard(said), "en") == []
    words = heard(said, pauses={3: 0.4})
    assert corrected(words, find(words, "en")) == "We meet on Tuesday at noon"


def test_marks_of_the_removed_copy_are_kept():
    words = heard("I will bring the, the, big one")
    assert corrected(words, find(words, "en")) == "I will bring the, big one"


@pytest.mark.parametrize("language", ["de", ""])
def test_other_languages_have_no_fixes(language):
    assert find(heard("the the في في"), language) == []


def test_the_last_part_of_a_recording_may_start_in_the_middle_of_a_repeat():
    """The server sends the last words only. "حي" is missing here, so the repeat looks like a slip."""
    late = [Heard(word.text, word.start + 60, word.end + 60) for word in heard("الصلاة حي على الصلاة حي على الفلاح")]
    assert find(late, "ar") == []


def test_no_words():
    assert find([], "en") == []


@pytest.mark.parametrize("language", list(RULES))
def test_more_words_never_take_a_fix_back(language):
    """The page applies a fix at once, so it must be there again when the list has grown. No two fixes overlap."""
    rules, chance = RULES[language], random.Random(1)
    some = [sorted(group)[:6] for group in (rules.unfinished, rules.doubtful, rules.openers, rules.closers, *rules.kinds)]
    vocabulary = [word for group in some for word in group] + ["Shop", "بيت", "5"]
    for _ in range(300):
        words: list[str] = []
        while len(words) < 25:
            words.append(chance.choice(vocabulary) + chance.choice(["", "", "", "", ",", "."]))
            if chance.random() < 0.4:
                words += words[-chance.randint(1, 4):]
            if chance.random() < 0.15:
                words += chance.choice(sorted(rules.markers)).split()
        spoken = heard(" ".join(words))
        earlier = set()
        for count in range(len(spoken) + 1):
            fixes = find(spoken[:count], language)
            assert earlier <= set(fixes)
            assert all(one.stop <= other.start for one, other in zip(fixes, fixes[1:]))
            assert all(0 <= fix.start < fix.stop <= count for fix in fixes)
            earlier = set(fixes)
