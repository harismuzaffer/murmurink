"""Learning from whole pages. Needs the reader's weights, and takes minutes."""
import dataclasses

import numpy as np
import pytest

from murmurink.handwriting import PageProblem, imitation, learning
from murmurink.handwriting.reader import MODEL_FILE, MODEL_FOLDER, Reader, scale_line
from tests.handwriting.make_page import TEXT, make_page

pytestmark = pytest.mark.skipif(not (MODEL_FOLDER / MODEL_FILE).exists(),
                                reason="run `python -m murmurink.handwriting.download` first")
# The full list makes learning slow, and what it does is the same for a few words.
FEW_WORDS = ["كتب", "إلى", "الكتب"]


@pytest.fixture(scope="module")
def reader():
    return Reader()


@pytest.fixture(scope="module")
def profile():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(learning, "COMMON_WORDS", FEW_WORDS)
        return imitation.learn([make_page()], [TEXT], lambda done: None)


def test_a_page_whose_lines_were_counted_wrongly_is_read(reader, monkeypatch):
    """As on a page of the test set: five lines, of which the first guess saw two."""
    text = "\n".join([TEXT, TEXT])
    monkeypatch.setattr(learning, "guess_line_counts", lambda ink: [2, 6])
    _, layout = learning.read_layout(make_page(text), reader)
    assert len(layout.lines) == 6


def test_a_clear_page_is_not_read_with_other_line_counts(reader, monkeypatch):
    monkeypatch.setattr(learning, "read_with_other_counts", lambda *given: pytest.fail("this only takes time"))
    learning.read_layout(make_page(), reader)


def test_a_flat_strip_does_not_become_a_huge_picture(reader):
    """The edge of a page, 24 pixels high and as wide as the page, once took 600 MB to read."""
    line = scale_line(np.ones((24, 2052), np.float32))
    assert line.shape[1] < 6000
    scores, step = reader.scores(np.ones((24, 2052), np.float32))
    assert len(scores) * step == pytest.approx(2052, rel=0.01)  # places are still columns of the strip


def problem_of(pages, texts):
    with pytest.raises(PageProblem) as raised:
        imitation.learn(pages, texts, lambda done: None)
    return raised.value.code, raised.value.page


def test_line_breaks_are_found_when_the_text_has_none(reader):
    _, layout = learning.find_layout(make_page(), TEXT.replace("\n", " "), reader)
    assert layout.texts == TEXT.splitlines()


@pytest.mark.parametrize("word", ["كلمة", "إلى،", "٢٠٢٦", "نصّ", ".", "Firefox", "صديق"])
def test_words_are_drawn_from_a_learned_hand(profile, word):
    ink = profile.draw_word(word, 0)
    assert ink.width > 1 and ink.advance > 0


def test_learned_hand_uses_the_page_and_survives_saving(profile, tmp_path):
    samples = [s for some in profile.hand.samples.values() for s in some]
    assert sum(not s.from_font for s in samples) > 20
    profile.save(tmp_path)
    loaded = imitation.load(tmp_path)
    for word in ("صديق", "كريم", "كتب"):
        for seed in range(4):
            assert loaded.draw_word(word, seed) == profile.draw_word(word, seed)


def test_blank_page_is_named():
    blank = np.full((900, 1200), 250, np.uint8)
    assert problem_of([blank], ["نص"]) == ("blank_page", 1)


def test_a_dark_photo_is_not_handwriting():
    noise = np.random.default_rng(0).integers(0, 255, (60, 80), np.uint8)
    photo = np.kron(noise, np.ones((15, 15), np.uint8))
    code, page = problem_of([photo], ["نص حكيم"])
    assert code in ("not_handwriting", "text_mismatch") and page == 1


@pytest.mark.parametrize("other", [
    "العلم نور والجهل ظلام فاطلبوا العلم في كل مكان وزمان ولا تبخلوا به على الناس أبدا",
    "هذا نص آخر لا علاقة له بالصفحة المكتوبة " * 5,
    "نص قصير",
])
def test_the_text_of_another_page_is_refused(other):
    assert problem_of([make_page()], [other]) == ("text_mismatch", 1)


@pytest.mark.parametrize("first, second, changes", [
    ("", "نص", 2), ("كتاب", "كتب", 1), ("سلام", "سلام", 0), ("قلم", "علم", 1)])
def test_edit_distance(first, second, changes):
    assert learning.edit_distance(first, second) == changes


def test_a_sideways_page_is_turned(reader):
    _, layout = learning.find_layout(np.rot90(make_page()), TEXT, reader)
    assert layout.texts == TEXT.splitlines()


def test_a_photo_with_shadow_on_a_dark_table_reads_like_the_scan(reader):
    page = make_page()
    height, width = page.shape
    table = np.full((height + 160, width + 160), 60.0)
    table[80:-80, 80:-80] = page
    light = np.linspace(1.0, 0.55, table.shape[1])  # the lamp stands on the left
    _, layout = learning.find_layout((table * light).astype(np.uint8), TEXT, reader)
    assert layout.texts == TEXT.splitlines()


def test_cancelling_works_while_the_text_is_matched():
    class Cancelled(Exception):
        pass

    calls = []

    def cancel(done):
        calls.append(done)
        if len(calls) == 3:
            raise Cancelled

    with pytest.raises(Cancelled):
        imitation.learn([make_page()], ["نص آخر"], cancel)
    assert max(calls) < 0.3


@pytest.mark.parametrize("quarter_turns", [0, 1, 2, 3])
def test_a_page_without_a_text_is_read(reader, quarter_turns):
    _, layout = learning.read_layout(np.rot90(make_page(), quarter_turns), reader)
    read, wanted = "".join("".join(layout.texts).split()), "".join(TEXT.split())
    assert len(layout.texts) == len(TEXT.splitlines())
    # Turning blurs this small drawn page. The one real page tried sideways went from 6% to 13% misread.
    assert learning.edit_distance(read, wanted) < (0.4 if quarter_turns % 2 else 0.15) * len(wanted)


def test_a_hand_is_learned_from_the_picture_alone(monkeypatch):
    monkeypatch.setattr(learning, "COMMON_WORDS", FEW_WORDS)
    hand = imitation.learn([make_page()], [""], lambda done: None).hand
    assert sum(not s.from_font for some in hand.samples.values() for s in some) > 20


def test_a_photo_without_a_text_is_refused():
    noise = np.random.default_rng(0).integers(0, 255, (60, 80), np.uint8)
    code, page = problem_of([np.kron(noise, np.ones((15, 15), np.uint8))], [""])
    assert code in ("not_handwriting", "unreadable_page") and page == 1


def test_a_scrap_of_faint_ink_is_not_a_letter(profile):
    sample = next(some[0] for some in profile.hand.samples.values() if len(some[0].letters) == 1)
    faint = dataclasses.replace(sample, ink=np.full_like(sample.ink, learning.INK / 2))
    assert learning.is_unclear(faint, profile.hand)
