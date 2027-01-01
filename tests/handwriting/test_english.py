"""Learning an English hand from whole pages, and drawing with it."""
import json
import time

import cv2
import numpy as np
import pytest

from murmurink.handwriting import PageProblem, imitation
from murmurink.handwriting.english import drawing, learning
from murmurink.handwriting.english.cutting import CutWord, tidy
from murmurink.handwriting.english.pages import Place, drop_dirt, find_slant, given_words, lean, read_written_page
from murmurink.handwriting.english.profile import EnglishProfile
from murmurink.handwriting.english.reader import EnglishReader
from murmurink.handwriting.english.words import changed_letters, word_list
from murmurink.handwriting.installed import is_installed
from tests.handwriting.make_english_page import TEXT, make_page, printed_hand
from tests.handwriting.make_page import make_page as make_arabic_page

needs_reader = pytest.mark.skipif(not is_installed("en"), reason="run `python -m murmurink.handwriting.download` first")
# The full list makes learning slow, and what it does is the same for a few words.
FEW_WORDS = ["market", "friend", "bread", "tree", "with"]


@pytest.fixture(scope="module")
def reader():
    return EnglishReader()


@pytest.fixture(scope="module")
def profile():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(learning, "COMMON_WORDS", FEW_WORDS * 5)
        return imitation.learn([make_page()], [""], lambda done: None, "en")


def words_of(page):
    return [word.text for line in page.lines for word in line.words]


def problem_of(page, text=""):
    with pytest.raises(PageProblem) as raised:
        imitation.learn([make_page(), page], ["", text], lambda done: None, "en")
    return raised.value.code, raised.value.page


# --- Reading pages

@needs_reader
@pytest.mark.parametrize("quarter_turns", [0, 1, 2, 3])
def test_a_page_is_read_whichever_way_it_lies(reader, quarter_turns):
    page = read_written_page(np.rot90(make_page(), quarter_turns), "", reader)
    assert len(page.lines) == 4
    assert len(set(words_of(page)) & set(TEXT.split())) >= 0.8 * len(TEXT.split())


@needs_reader
@pytest.mark.parametrize("degrees", [-6, 6])
def test_a_tilted_photo_is_read(reader, degrees):
    page = cv2.copyMakeBorder(make_page(), 150, 150, 80, 80, cv2.BORDER_CONSTANT, value=245)
    height, width = page.shape
    turn = cv2.getRotationMatrix2D((width / 2, height / 2), degrees, 1)
    tilted = cv2.warpAffine(page, turn, (width, height), borderValue=245)
    read = words_of(read_written_page(tilted, "", reader))
    assert len(set(read) & set(TEXT.split())) >= 0.8 * len(TEXT.split())


@needs_reader
def test_a_given_text_is_spread_over_the_lines(reader):
    page = read_written_page(make_page(), TEXT.replace("\n", " "), reader)
    assert [" ".join(word.text for word in line.words) for line in page.lines] == TEXT.splitlines()
    assert all(word.sure for line in page.lines for word in line.words)


@needs_reader
def test_letters_are_found_in_their_order(reader):
    for line in read_written_page(make_page(), "", reader).lines:
        centres = [place.centre for word in line.words for place in word.places]
        assert centres == sorted(centres) and centres[-1] < line.ink.shape[1]


# --- Pages that cannot be used

@needs_reader
def test_unusable_pages_are_named():
    noise = np.random.default_rng(0).integers(0, 255, (60, 80), np.uint8)
    assert problem_of(np.full((900, 1200), 250, np.uint8)) == ("blank_page", 2)
    assert problem_of(np.kron(noise, np.ones((15, 15), np.uint8)))[0] in ("not_handwriting", "unreadable_page")
    assert problem_of(make_page(), "This is the text of some other page. " * 4) == ("text_mismatch", 2)


@needs_reader
def test_arabic_is_refused_within_seconds(reader):
    page = make_arabic_page("ذهب نوح مع صديق كريم إلى السوق\nوقال هذا يوم جميل جدا\n" * 4)
    started = time.process_time()
    with pytest.raises(PageProblem) as raised:
        read_written_page(page, "", reader)
    assert raised.value.code == "unreadable_page"
    assert time.process_time() - started < 30  # of all processors together


@needs_reader
def test_cancelling_works_at_every_step(monkeypatch):
    class Cancelled(Exception):
        pass

    def cancel_after(share):
        def progress(done):
            if done >= share:
                raise Cancelled
        return progress

    monkeypatch.setattr(learning, "COMMON_WORDS", FEW_WORDS * 5)
    for share in (0.02, 0.3, 0.4, 0.55, 0.75):
        with pytest.raises(Cancelled):
            imitation.learn([make_page()], [""], cancel_after(share), "en")


# --- The learned hand

@needs_reader
def test_the_letters_of_the_page_are_used(profile):
    own = {letter for letter in profile.hand.samples if len(letter) == 1}
    assert len(own) >= 15
    assert not any(sample.from_font for some in profile.hand.samples.values() for sample in some)


@needs_reader
def test_a_saved_hand_draws_the_same_and_knows_its_language(profile, tmp_path):
    profile.save(tmp_path)
    assert json.loads((tmp_path / "profile.json").read_text())["language"] == "en"
    loaded = imitation.load(tmp_path)
    assert loaded.language == "en"
    for word in ("market", "Friday,", "2026"):
        for seed in range(4):
            assert loaded.draw_word(word, seed) == profile.draw_word(word, seed)


@needs_reader
def test_drawn_words_can_be_read(profile, reader):
    for word in ("market", "friend", "bought"):
        ink = drawing.upright(drawing.draw_word(profile.hand, word, 0).ink)
        logp, _ = reader.scores(np.pad(ink, 20))
        assert reader.read(logp).strip() == word


# --- Without the reader

def test_every_word_can_be_drawn_without_samples():
    hand = EnglishProfile(printed_hand())
    for word in ("Hello", "don’t", "café", "x", "“Yes!”", "19,500", "ﬁne", "&", "extraordinarily"):
        ink = hand.draw_word(word, 0)
        assert ink.width > 1 and ink.advance > 0 and ink.png.startswith(b"\x89PNG")
    with pytest.raises(ValueError):
        hand.draw_word("\u200f", 0)


def test_the_same_seed_gives_the_same_ink():
    hand = EnglishProfile(printed_hand())
    assert hand.draw_word("same", 3) == hand.draw_word("same", 3)
    assert hand.draw_word("same", 3) != hand.draw_word("same", 4)


def test_words_are_drawn_from_left_to_right():
    """An l is tall and an o is not, so the left half of "loo" is the higher one."""
    ink = drawing.as_written(drawing.draw_word(printed_hand(), "loo", 0).ink, 0.0)
    half = ink.shape[1] // 2
    assert np.flatnonzero(ink[:, :half].any(1))[0] < np.flatnonzero(ink[:, half:].any(1))[0] - 5


def test_letters_that_are_not_joined_do_not_touch():
    ink = drawing.draw_word(printed_hand(), "ill", 0).ink > 0.2
    columns = ink.any(0)
    assert np.count_nonzero(np.diff(columns.astype(int)) == 1) >= 2


def test_slant_is_found_and_taken_out():
    page = 1 - make_page("tall hills tell\nlittle ladders").astype(np.float32) / 245
    for slant in (0.0, 0.3, 0.6):
        assert find_slant(lean(page, slant)) == pytest.approx(slant, abs=0.11)


def test_dirt_is_removed_and_dots_stay():
    ink = np.zeros((300, 200), np.float32)
    ink[40:95, 50:54] = 1  # the stroke of an i
    ink[28:32, 50:54] = 1  # its dot
    ink[60:63, 80:84] = 0.4  # a faint scrap
    ink[250:254, 100:104] = 1  # a speck far below
    kept = drop_dirt(ink, 4.0)
    assert (kept[:, :60] == ink[:, :60]).all() and not kept[:, 60:].any()


def test_the_word_list_offers_near_words():
    assert "market" in word_list().near("markef")
    assert "dinner" in word_list().near("dinnr")
    assert word_list().near("qqqqqqqq") == []


@pytest.mark.parametrize("first, second, changes", [("", "ab", 2), ("tree", "three", 1), ("same", "same", 0), ("cat", "cut", 1)])
def test_changed_letters(first, second, changes):
    assert changed_letters(first, second) == changes


def test_a_text_that_is_too_long_for_the_page_is_refused():
    class Letters:
        def characters(self, text):
            return [1] * len(text)

    with pytest.raises(PageProblem, match="text_mismatch"):
        given_words([np.zeros((10, 5))], "far too many letters", Letters())


def test_a_crumb_goes_back_to_the_letter_it_belongs_to():
    """The seam cut a chip off the first letter; the chip stands apart from the second one."""
    owner = np.zeros((40, 60), np.int32)
    owner[5:35, 5:20] = 1
    owner[10:14, 20:23] = 2  # the chip
    owner[5:35, 35:50] = 2
    owner[0:4, 40:44] = 2  # the dot of the i
    tidied = tidy(owner, ["a", "i"], 4.0)
    assert tidied[11, 21] == 1 and tidied[2, 42] == 2
    assert tidy(owner, ["a", "n"], 4.0)[2, 42] == 0  # an n has no dot, so it is dirt


def test_a_comma_that_was_not_named_is_not_a_part_of_the_letter():
    owner = np.zeros((40, 60), np.int32)
    owner[5:35, 5:20] = 1
    owner[25:39, 24:28] = 1
    assert not tidy(owner, ["e"], 4.0)[:, 20:].any()


def cut_word(text, **strokes):
    """A word of letters 20 pixels high that stand on row 60. `strokes` name the rows, and maybe the width, of letters that differ, by place."""
    owner = np.zeros((100, 30 * len(text)), np.int32)
    for k in range(len(text)):
        top, bottom, *width = strokes.get(f"at{k}", (40, 60))
        owner[top:bottom, 30 * k + 5:30 * k + 5 + (width or [15])[0]] = k + 1
    places = [Place(letter, 30 * k + 12, 0.0) for k, letter in enumerate(text)]
    return CutWord(text, True, places, 0, owner, [None] * (len(text) - 1), [True] * (len(text) - 1))


def test_a_letter_with_ink_of_the_line_above_is_set_aside():
    level = np.full(200, 60.0)
    words = [cut_word("dad", at0=(20, 60), at2=(20, 60)), cut_word("add", at1=(20, 60), at2=(2, 60)), cut_word("an")]
    outgrown = learning.find_outgrown([(word, level) for word in words], 20.0)
    assert outgrown == {(id(words[1]), 2)}


def test_a_letter_that_hangs_below_the_line_is_set_aside():
    level = np.full(200, 60.0)
    words = [cut_word("nan"), cut_word("nan", at0=(40, 70))]
    assert learning.find_outgrown([(word, level) for word in words], 20.0) == {(id(words[1]), 0)}


def test_a_narrow_letter_is_set_aside_with_its_neighbours():
    """In "yd" the y had got the bowl of the d."""
    level = np.full(200, 60.0)
    words = [cut_word("nun"), cut_word("nun", at1=(40, 60, 5))]
    words.append(cut_word("uu"))
    outgrown = learning.find_outgrown([(word, level) for word in words], 20.0)
    assert outgrown == {(id(words[1]), k) for k in (0, 1, 2)}


def test_the_letter_before_a_comma_without_ink_is_set_aside():
    """The comma touched the e, which got its ink."""
    word = cut_word("me,", at2=(0, 0))
    assert learning.beside_nothing([word]) == {(id(word), 1), (id(word), 3)}


def test_a_dot_is_seen_above_its_letter():
    letter = np.zeros((40, 20), bool)
    letter[15:35, 8:12] = True
    assert not learning.has_dot(letter)
    letter[5:9, 10:14] = True
    assert learning.has_dot(letter)
    assert not learning.has_dot(np.zeros((40, 20), bool))


# --- Beside Arabic

def test_a_profile_without_a_language_is_arabic(tmp_path):
    from murmurink.handwriting.imitation import ImitatedHand
    from tests.handwriting.make_page import printed_hand as arabic_hand
    ImitatedHand(arabic_hand()).save(tmp_path)
    assert "language" not in json.loads((tmp_path / "profile.json").read_text())
    assert imitation.load(tmp_path).language == "ar"


def test_a_hand_from_a_newer_version_is_refused(tmp_path):
    EnglishProfile(printed_hand()).save(tmp_path)
    profile = json.loads((tmp_path / "profile.json").read_text())
    (tmp_path / "profile.json").write_text(json.dumps(profile | {"version": 99}))
    with pytest.raises(ValueError):
        imitation.load(tmp_path)
