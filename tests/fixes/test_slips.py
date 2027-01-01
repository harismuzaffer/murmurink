"""Slips of the tongue: what is removed, and above all what must stay."""
import random

import pytest

from murmurink.fixes import Heard
from murmurink.fixes.slips import RULES, find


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
    ("en", "I think we should I think we should wait", "I think we should wait"),
    ("en", "I went to I went to the market", "I went to the market"),
    ("en", "Yesterday I went to. I went to the market", "Yesterday I went to the market"),
    ("en", "I went to, I went to the market", "I went to the market"),
    ("en", "I went to I went to I went to the market", "I went to the market"),
    ("en", "I went to. I went to. I went to the market", "I went to the market"),
    ("en", "I want to go I want to go home", "I want to go home"),
    ("en", "The boats are in the the boats are in the harbour", "The boats are in the harbour"),
    ("en", "It was It was a good day", "It was a good day"),
    ("en", "I went to the, I went to a market", "I went to a market"),
    ("en", "I went to the I went home", "I went home"),
    ("en", "I went to. went to the market", "I went to the market"),
    ("en", "I want to go. to go home", "I want to go home"),
    ("en", "A former policeman... a former policeman has come", "A former policeman has come"),
    ("ar", "ذهبت إلى. ذهبت إلى السوق", "ذهبت إلى السوق"),
    ("ar", "ذهبت إلى ذهبت إلى ذهبت إلى السوق", "ذهبت إلى السوق"),
    ("ar", "أريد أن أذهب أريد أن أذهب إلى البيت", "أريد أن أذهب إلى البيت"),
    ("ar", "لقد جلس على، لقد جلس في البيت", "لقد جلس في البيت"),
    ("ur", "میں نے کہا میں نے کہا کہ وہ آئے گا", "میں نے کہا کہ وہ آئے گا"),
    ("ur", "ہم کل شام کو ہم کل شام کو لاہور جائیں گے", "ہم کل شام کو لاہور جائیں گے"),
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
    ("en", "I went I went to the market", "I went to the market"),
    ("en", "I want to go, I want to go home", "I want to go home"),
    ("en", "I want to go. I want to go home", "I want to go home"),
    ("en", "I don't want to. I don't want to go", "I don't want to go"),
    ("en", "I want, I wanted to say it", "I wanted to say it"),
    ("en", "Famous singers. singers from everywhere came", "Famous singers from everywhere came"),
    ("ar", "أنا ذهبت أنا ذهبت إلى السوق", "أنا ذهبت إلى السوق"),
    ("ur", "میں بازار میں بازار گیا تھا", "میں بازار گیا تھا"),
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
        I went to school, I went to work, I went home|I went to school I went to work I went home
        Thank you. Thank you very much|I know, I know, but it is late|I went to the market. I went to the market
        My number is five zero one five zero one two|Spell it A B C A B C D|Do you want to? Do you want to go
        Four feet by four feet by six is enough|There is plan A, there is plan B too|Being afraid of being afraid is bad|We read my brain or your brain or your teacher's brain
        World War I. World War I was long|The boxes. The boxes are full|He said "go to" go to the shop|from day to day to day it changed
        God is great God is great they said|No, in the house there is nobody""",
    "ar": """هذا جيد جدا جدا اليوم|تعلمنا شيئا فشيئا كل يوم|سبحان الله سبحان الله الحمد لله|سبحان الله وبحمده سبحان الله العظيم
        حي على الصلاة حي على الصلاة حي على الفلاح حي على الفلاح|الله أكبر الله أكبر لا إله إلا الله
        لا إله إلا الله لا إله إلا الله محمد رسول الله|أشهد أن لا إله إلا الله أشهد أن لا إله إلا الله
        فبأي آلاء ربكما تكذبان فبأي آلاء ربكما تكذبان|كلا إذا دكت الأرض دكا دكا وجاء ربك والملك صفا صفا
        هيهات هيهات لما توعدون|قرأته كلمة كلمة حتى النهاية|لا لا أريد هذا|لم لم تخبرني بهذا|نعم نعم صحيح
        شاهدته على سي إن إن أمس|شاهدته على سي ان ان أمس|ما ما قلته صحيح|من بيت إلى بيت إلى بيت|رقمي خمسة خمسة صفر صفر
        حجمه 10 على 10 على 30 سنتمترا|رقمي خمسة صفر واحد خمسة صفر واحد ستة|يا رب العالمين يا رب العالمين ارحمنا|ذهبت إلى المدرسة، ذهبت إلى العمل
        نلتقي يوم الاثنين لا يوم الثلاثاء إن شاء الله|مَن مِن الطلاب حضر|إذاً إذا جاء فأخبرني""",
    "ur": """وہ آہستہ آہستہ چل رہا تھا|میں نے بار بار کہا تھا|ہم روز روز نہیں جاتے|گھر گھر میں خوشی ہے
        سب اپنے اپنے گھر گئے|ایک ایک کر کے آؤ|آپ نے کیا کیا دیکھا|کون کون آئے گا|جو جو آنا چاہے آئے|وہ کبھی کبھی آتا ہے
        جیسے جیسے وقت گزرا|کام کر کر کے تھک گیا|نہیں نہیں ایسا مت کہو|ہاں ہاں ٹھیک ہے|بہت بہت شکریہ آپ کا
        اس کام میں میں بھی ہوں|تو تو میرا دوست ہے|سبحان اللہ سبحان اللہ کیا بات ہے|ہم گھر میں نہیں دفتر میں ہیں
        تیری اکھیاں نے، اکھیاں نے ماریا
        میرا نمبر پانچ صفر ایک پانچ صفر ایک دو|لا الہ الا اللہ لا الہ الا اللہ محمد رسول اللہ|وہ آہستہ آہستہ آہستہ آہستہ چلا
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


def test_a_pause_shows_where_a_new_start_begins():
    said = "Then he said we want to see we want to see the house"
    words = heard(said)
    assert not any(fix.is_sure for fix in find(words, "en"))
    words = heard(said, pauses={2: 0.6})
    fixes = find(words, "en")
    assert corrected(words, fixes) == "Then he said we want to see the house"
    assert all(fix.is_sure for fix in fixes)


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
            words.append(chance.choice(vocabulary) + chance.choice(["", "", "", "", ",", ".", "..."]))
            if chance.random() < 0.4:
                words += words[-chance.randint(1, 4):][:chance.choice([4, 4, 2])]  # or only the start of it
            if chance.random() < 0.15:
                words += chance.choice(sorted(rules.markers)).split()
        said = " ".join(words)
        spoken = heard(said, {index: 0.6 for index in range(len(said.split())) if chance.random() < 0.1})
        earlier = set()
        for count in range(len(spoken) + 1):
            fixes = find(spoken[:count], language)
            assert earlier <= set(fixes)
            assert all(one.stop <= other.start for one, other in zip(fixes, fixes[1:]))
            assert all(0 <= fix.start < fix.stop <= count for fix in fixes)
            earlier = set(fixes)
