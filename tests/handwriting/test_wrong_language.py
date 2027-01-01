"""A page in another language than the chosen one is refused before it is learned. An Urdu page under Arabic is not: the
reader for Arabic sees Arabic letters in it, about as clearly as in an Arabic page."""
import pytest

from murmurink.handwriting import PageProblem, imitation, learning
from murmurink.handwriting.installed import is_installed
from tests.handwriting.make_english_page import make_page as make_english_page
from tests.handwriting.make_page import TEXT, make_page
from tests.handwriting.test_urdu import urdu_page

PAGES = {"ar": lambda: make_page("\n".join([TEXT] * 2)), "en": make_english_page, "ur": urdu_page}


@pytest.mark.skipif(not (is_installed("en") and is_installed("ur")), reason="run `python -m murmurink.handwriting.download` first")
@pytest.mark.parametrize("written, chosen", [("en", "ar"), ("en", "ur"), ("ar", "en"), ("ar", "ur"), ("ur", "en")])
def test_a_page_in_another_language_is_refused(written, chosen):
    with pytest.raises(PageProblem, match="unreadable_page"):
        imitation.learn([PAGES[written]()], [""], lambda done: None, chosen)


def test_urdu_is_told_by_its_own_letters():
    assert learning.looks_urdu("یہ گھر بڑا ہے")
    assert not learning.looks_urdu("هذا بيت كبير جدا")
    assert not learning.looks_urdu("ہذا بیت کبیر جدا")  # the same words as the reader for Urdu writes them


def test_latin_letters_are_told_from_arabic_ones():
    assert learning.is_latin(["the quick", "brown fox"])
    assert not learning.is_latin(["اشتريت Firefox من السوق"]) and not learning.is_latin(["٢٠٢٦"])
