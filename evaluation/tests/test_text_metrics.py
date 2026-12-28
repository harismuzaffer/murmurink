"""Tests for Arabic normalisation and error rates."""

import pytest

from text_metrics import edit_distance, normalise, score


@pytest.mark.parametrize("raw, expected", [
    ("السَّلامُ عَلَيْكُم", "السلام عليكم"),
    ("مـــرحبا", "مرحبا"),
    ("نعم، شكراً!", "نعم شكرا"),
    ("عام ٢٠٢٤", "عام 2024"),
    ("ﻻ", "لا"),
    ("\u200fمر\u200fحبا  \n بك", "مرحبا بك"),
    ("", ""),
])
def test_strict_normalisation(raw, expected):
    assert normalise(raw) == expected


def test_lenient_folds_common_spelling_variants():
    assert normalise("إلى المدرسة أ", lenient=True) == normalise("الي المدرسه ا", lenient=True)
    assert normalise("إلى") != normalise("الي")


@pytest.mark.parametrize("reference, hypothesis, distance", [
    ("abc", "abc", 0), ("abc", "", 3), ("", "abc", 3), ("kitten", "sitting", 3),
])
def test_edit_distance(reference, hypothesis, distance):
    assert edit_distance(reference, hypothesis) == distance


def test_score_sums_over_the_corpus():
    result = score([("واحد اثنان ثلاثة", "واحد اثنان"), ("اربعة", "اربعة")])
    assert result["wer"] == pytest.approx(1 / 4)


def test_agrees_with_jiwer():
    jiwer = pytest.importorskip("jiwer")
    reference, hypothesis = "ذهب الولد الى المدرسة صباحا", "ذهب ولد المدرسة في صباح"
    result = score([(reference, hypothesis)])
    assert result["wer"] == pytest.approx(jiwer.wer(reference, hypothesis))
    assert result["cer"] == pytest.approx(jiwer.cer(reference, hypothesis))


def test_words_on_silence_are_counted_not_hidden():
    result = score([("", "شكرا لكم")])
    assert result["wer"] is None
    assert result["hallucinated_words"] == 2
