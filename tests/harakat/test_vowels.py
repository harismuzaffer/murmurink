"""Harakat are only ever added: whatever the model answers, the letters stay."""
import random
import unicodedata

import pytest

from murmurink.harakat.vowels import FATHA, FATHATAN, HARAKAT, LONGEST, SHADDA, SUKUN, Vowels, without_harakat

WORDS = ["كتب", "الدرسَ", "نصّ", "جدًا", "جداً", "2026", "٢٥،", "Firefox", "(نص)", "كـــتاب", "هٰذا", "ی", "لأنّ؟", "",
         "😀", "أ\u0654", "\u064e", "ﷲ", "كتاب\u200c", "كَّتب"]


def bare(words):
    return [without_harakat(word) for word in words]


@pytest.mark.parametrize("seed", range(20))
def test_removing_the_harakat_gives_the_words_back(seed):
    rng = random.Random(seed)
    answers = [*HARAKAT, "", SHADDA + FATHA, "x", "كلمة", "\n"]
    vowels = Vowels(lambda text: [rng.choice(answers) for _ in range(len(text) + rng.randint(-3, 3))])
    result = vowels.add(WORDS)
    assert bare(result) == bare(WORDS)


@pytest.mark.parametrize("words", [[], [""], ["", ""]])
def test_nothing_to_do(words):
    assert Vowels(lambda text: [""] * len(text)).add(words) == words


def test_only_letters_get_marks():
    words = ["2026", "٢٥،", "Firefox", "(!)", "😀", "ـ"]
    assert Vowels(lambda text: [FATHA] * len(text)).add(words) == words


def test_marks_that_are_there_stay():
    everywhere = Vowels(lambda text: [SUKUN] * len(text))
    assert everywhere.add(["كُتِبَ", "كُتب"]) == ["كُتِبَ", "كُتْبْ"]


def test_a_lone_shadda_gets_its_vowel():
    result = Vowels(lambda text: [FATHA] * len(text)).add(["نصّ"])[0]
    assert unicodedata.normalize("NFC", "نَصَّ") == result


def test_a_tanwin_on_the_alef_is_not_doubled():
    result = Vowels(lambda text: ["", FATHATAN, ""]).add(["جداً"])
    assert result == ["جدَاً"]


def test_a_combination_is_in_unicode_order():
    result = Vowels(lambda text: [SHADDA + FATHA] * len(text)).add(["مد"])[0]
    assert unicodedata.normalize("NFC", result) == result


def test_sentences_are_read_one_by_one_and_long_ones_are_cut():
    read = []

    def choose(text):
        read.append(text)
        return [""] * len(text)
    words = ["ذهب", "الولد.", "متى", "عاد؟"] + ["كلمة"] * 400
    assert Vowels(choose).add(words) == words
    assert read[:2] == ["ذهب الولد.", "متى عاد؟"]
    assert len(read) > 3 and max(map(len, read)) <= LONGEST + 1
