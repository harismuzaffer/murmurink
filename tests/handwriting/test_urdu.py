"""Urdu: its letters, the pieces that only Urdu needs, and learning from a page. The last part needs the reader's weights."""
import numpy as np
import pytest

from murmurink.handwriting import PageProblem, imitation, learning, urdu
from murmurink.handwriting.cutting import Group, Line, Piece, tail_below
from murmurink.handwriting.letters import Letter, clean, every_form, split_groups
from murmurink.handwriting.reader import MODEL_FILE
from murmurink.handwriting.reader import MODEL_FOLDER as ARABIC_READER
from murmurink.handwriting.samples import Hand, Sample
from murmurink.handwriting.urdu_reader import MODEL_FOLDER, UrduReader
from tests.handwriting.make_page import TEXT as ARABIC_TEXT
from tests.handwriting.make_page import make_page

TEXT = """آج میرے گھر میں بچے کھیل رہے ہیں
وہ کتاب پڑھ کر سڑک پر گئے
اپنی گاڑی سے بڑا شہر دیکھا"""
FEW_WORDS = ["کے", "میں", "گھر"]
needs_reader = pytest.mark.skipif(not (MODEL_FOLDER / MODEL_FILE).exists(),
                                  reason="run `python -m murmurink.handwriting.download` first")


def urdu_hand(stroke: float = 4.0) -> Hand:
    """A hand for Urdu that owns no samples and takes every letter from the base font."""
    return Hand(stroke, 90.0, 60.0, (0.45, 0.45), {"letter": [], "word": []}, {}, language="ur")


def urdu_page(text: str = TEXT) -> np.ndarray:
    return make_page(text, hand=urdu_hand())


# ---------- letters ----------
def test_the_language_of_the_page_keeps_ya_and_kaf_apart():
    assert clean("کی") == "كي"  # Arabic, as it always was
    assert clean("كيى", "ur") == "کیی"
    assert clean("ه", "ur") == "ہ"


def test_urdu_words_break_after_their_own_letters():
    groups = [[letter.text for letter in group] for group in split_groups("بڑے", "ur")]
    assert groups == [["ب", "ڑ"], ["ے"]]


def test_arabic_forms_know_nothing_of_urdu():
    assert not {form.text for form in every_form()} & set("ٹڈڑںےگپچ")
    assert {"ٹ", "ڈ", "ڑ", "ں", "ے", "گ", "ھ"} <= {form.text for form in every_form("ur")}


def test_ya_has_dots_only_where_the_next_letter_joins():
    assert Letter("ی", True, True).mark == ("below", "2")
    assert Letter("ی", True, False).mark is None


# ---------- the tail of a last ya ----------
def test_the_tail_that_runs_back_is_found_below_the_word():
    word = np.zeros((60, 100), bool)
    word[10:14, 20:80] = True  # the letters
    word[10:44, 16:20] = True  # the turn
    word[40:44, 16:90] = True  # the tail
    tail = tail_below(word, stroke=4)
    assert tail[41, 60] and not tail[11, 60]


def test_a_word_without_such_a_tail_is_cut_as_usual():
    word = np.zeros((60, 100), bool)
    word[30:34, 10:90] = True
    assert tail_below(word, stroke=4) is None


# ---------- letters that are built ----------
def body(text: str, right: bool, left: bool) -> Sample:
    """A sample that counts as the writer's own."""
    sample = urdu_hand().font_sample(Letter(text, right, left))
    sample.from_font, sample.cost = False, 0.5
    return sample


def test_letters_the_page_lacks_are_built_from_the_writers_strokes():
    hand = urdu_hand()
    families = {(Letter(text, right, left),): [body(text, right, left)]
                for text, right, left in [("ر", False, False), ("ک", False, True), ("ب", True, False), ("ھ", False, True)]}
    hand.samples = {(form,): [] for form in every_form("ur")}
    urdu.add_built(hand, families, {})
    for letter in (Letter("ڑ", False, False), Letter("گ", False, True), Letter("ک", False, False), Letter("ھ", True, False)):
        assert any(not sample.from_font for sample in hand.samples[(letter,)]), letter


def test_a_page_with_enough_of_a_letter_needs_none_that_are_built():
    hand, letter = urdu_hand(), Letter("ڑ", False, False)
    hand.samples[(letter,)] = [body("ڑ", False, False) for _ in range(urdu.ENOUGH)]
    urdu.put(hand, letter, [body("ڑ", False, False)])
    assert len(hand.samples[(letter,)]) == urdu.ENOUGH


@pytest.mark.parametrize("arabic, joins, wanted", [("ي", True, "ی"), ("ي", False, None), ("ه", False, "ہ"), ("ه", True, "ھ"),
                                                   ("ك", False, None), ("إ", False, None), ("ب", True, "ب")])
def test_an_arabic_page_gives_only_ink_that_urdu_has_too(arabic, joins, wanted):
    letter = urdu.from_arabic(Letter(arabic, True, joins))
    assert (letter.text if letter else None) == wanted


# ---------- whole pages ----------
@pytest.fixture(scope="module")
def reader():
    return UrduReader()


@pytest.fixture(scope="module")
def profile():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(urdu, "COMMON_WORDS", FEW_WORDS)
        return imitation.learn([urdu_page()], [TEXT], lambda done: None, "ur")


@needs_reader
def test_the_reader_finds_the_letters_from_right_to_left(reader):
    line = 1 - urdu_page("میں گھر").astype(np.float32) / 245
    places = [found.centre for found in reader.find(line, "میں گھر")]
    assert places == sorted(places, reverse=True)


@needs_reader
@pytest.mark.parametrize("word", ["لڑکی", "ڈاکٹر", "ٹھیک", "گاؤں", "ہے۔", "۲۰۲۶", "چائے", "ژالہ"])
def test_urdu_words_are_drawn_from_a_learned_hand(profile, word):
    ink = profile.draw_word(word, 0)
    assert ink.width > 1 and ink.advance > 0


@needs_reader
def test_an_urdu_hand_survives_saving(profile, tmp_path):
    samples = [s for some in profile.hand.samples.values() for s in some]
    assert sum(not s.from_font for s in samples) > 20
    profile.save(tmp_path)
    loaded = imitation.load(tmp_path)
    assert loaded.hand.language == "ur"
    for word in ("میں", "گھر", "بچے"):
        assert loaded.draw_word(word, 1) == profile.draw_word(word, 1)


@needs_reader
def test_an_urdu_page_with_another_text_is_refused():
    with pytest.raises(PageProblem) as raised:
        imitation.learn([urdu_page()], ["یہ بالکل دوسری تحریر کا صفحہ ہوگا"], lambda done: None, "ur")
    assert raised.value.code == "text_mismatch"


def test_an_unknown_language_is_refused():
    with pytest.raises(ValueError):
        learning.learn_hand([make_page()], [""], lambda done: None, "fr")


def test_letters_that_were_guessed_and_unsure_are_not_learned():
    pieces = [Piece(Letter("م", False, True), 50.0, -0.01), Piece(Letter("پ", True, False), 20.0, -0.7)]
    line = Line(None, None, np.zeros((1, 5)), np.zeros(1), 10.0, 4.0, [Group(pieces, 0)])
    urdu.doubt_names([line])
    assert not any(piece.misnamed for piece in pieces)  # the text was given
    line.text_is_guessed = True
    urdu.doubt_names([line])
    assert [piece.misnamed for piece in pieces] == [False, True]


@needs_reader
@pytest.mark.skipif(not (ARABIC_READER / MODEL_FILE).exists(), reason="run `python -m murmurink.handwriting.download` first")
def test_an_arabic_page_can_teach_urdu(monkeypatch):
    monkeypatch.setattr(urdu, "COMMON_WORDS", FEW_WORDS)
    hand = learning.learn_hand([make_page()], [ARABIC_TEXT], lambda done: None, "ar", writes="ur")
    assert hand.language == "ur"
    for letter in (Letter("پ", False, True), Letter("گ", False, True)):
        assert any(not sample.from_font for sample in hand.samples[(letter,)]), letter
