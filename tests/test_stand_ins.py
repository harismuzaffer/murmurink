"""The font handwriting used by the fast tests keeps to the interface of a handwriting method."""
import io

import numpy as np
import pytest
from PIL import Image

from murmurink.handwriting import PageProblem, stand_in

PAGE = np.full((900, 1200), 255, np.uint8)
PAGE[100:110, 200:900] = 0


@pytest.fixture
def profile():
    return stand_in.learn([PAGE], ["نص"], lambda progress: None)


@pytest.mark.parametrize("word", ["كلمة", "إلى،", "٢٠٢٦", "نصّ", ".", "Firefox"])
def test_ink_fits_its_description(profile, word):
    ink = profile.draw_word(word, 0)
    picture = Image.open(io.BytesIO(ink.png))
    assert picture.size == (ink.width, ink.height)
    assert picture.getchannel("A").getextrema()[1] > 200
    assert ink.advance > 0


def test_same_seed_gives_the_same_ink_after_saving(profile, tmp_path):
    profile.save(tmp_path)
    loaded = stand_in.load(tmp_path)
    assert loaded.draw_word("كلمة", 1) == profile.draw_word("كلمة", 1)
    assert loaded.draw_word("كلمة", 1) != profile.draw_word("كلمة", 2)


def test_blank_page_is_named():
    with pytest.raises(PageProblem) as problem:
        stand_in.learn([PAGE, np.full_like(PAGE, 250)], ["نص", "نص"], lambda progress: None)
    assert (problem.value.code, problem.value.page) == ("blank_page", 2)
