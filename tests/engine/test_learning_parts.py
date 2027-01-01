"""The checks of web/engine/learning/ that need no browser: text, picture files and ink.npz, against Python's."""
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from murmurink.handwriting.english.drawing import clean as clean_english
from murmurink.handwriting.letters import clean
from murmurink.server.problems import Problem
from murmurink.server.uploads import check_text, decode_page

HERE = Path(__file__).parent


def node(what: str, given: bytes) -> bytes:
    """What tests/engine/test_learning_parts.mjs prints."""
    result = subprocess.run(["node", str(HERE / "test_learning_parts.mjs"), what], input=given, capture_output=True)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout


TEXTS = ["", " \n\t\n", "ذهب  نوح\r\n\r\n مع\u00a0صديق \u2028ثم", "abc", "١٢٣", "كَتَبَ عـــلى", "علی کتاب", "كيف هٰذه ایک گھڑی ٱلله ﷲ", "ﻻ ﷺ", "ا" * 5000,
         "ا" * 5001, "ا\n" * 2500, "😀 بيت", "بيت\x1cكبير\x85جدا", "Don’t  stop —\nshe said “now”.", "naïve ﬁne\u200d", "ٹ گ", "— 5"]


def by_python(text: str, language: str) -> list:
    """The text as learning gets it, or the code of the problem."""
    try:
        tidy = check_text(text, 3, language)
    except Problem as problem:
        return [problem.code, problem.page]
    if language == "en":  # with the plain quotes and dashes that the reader knows
        return ["\n".join(" ".join(" ".join(map(clean_english, line.split())).split()) for line in tidy.splitlines())]
    return ["\n".join(" ".join(clean(line, language).split()) for line in tidy.splitlines())]


def test_texts_are_checked_like_on_the_server():
    given = [(text, language) for text in TEXTS for language in ("ar", "ur", "en")]
    assert json.loads(node("texts", json.dumps(given).encode())) == [by_python(*one) for one in given]


def picture(form: str, size=(900, 700), **options) -> bytes:
    out = io.BytesIO()
    noise = np.random.default_rng(1).integers(0, 255, (size[1], size[0], 3), np.uint8)
    Image.fromarray(noise).save(out, form, **options)
    return out.getvalue()


def cut(content: bytes) -> bytes:
    return content[:len(content) * 2 // 3]


FILES = {
    "jpeg": picture("JPEG"), "progressive": picture("JPEG", progressive=True), "png": picture("PNG"),
    "webp": picture("WEBP"), "lossless webp": picture("WEBP", lossless=True, size=(801, 33)),
    "jpeg with a remark": picture("JPEG", comment=b"\xff\xd9 not the end"),
    "cut jpeg": cut(picture("JPEG")), "cut png": cut(picture("PNG")), "cut webp": cut(picture("WEBP")),
    "small": picture("PNG", size=(799, 700)), "long enough": picture("PNG", size=(30, 800)),
    "gif": picture("GIF"), "bmp": picture("BMP"), "nothing": b"", "text": b"hello, this is no picture at all, only text",
}


@pytest.mark.parametrize("name", FILES)
def test_files_are_checked_like_on_the_server(name):
    try:
        decode_page(FILES[name], 2)
        expected = None
    except Problem as problem:
        expected = [problem.code, problem.page]
    if name == "cut webp":
        expected[0] = "damaged_picture"  # Pillow cannot tell, and says "not_a_picture"
    assert json.loads(node("file", FILES[name])) == expected


def test_a_picture_with_too_many_pixels_is_refused():
    out = io.BytesIO()
    Image.new("1", (8000, 7501)).save(out, "PNG")
    assert json.loads(node("file", out.getvalue())) == ["picture_too_large", 2]


def test_a_photo_in_the_iphones_form_gets_its_own_problem():
    heic = b"\x00\x00\x00\x24ftypheic\x00\x00\x00\x00mif1MiHEmiafheic" + bytes(500)
    assert json.loads(node("file", heic)) == ["heic_picture", 2]


def test_numpy_reads_the_ink():
    chance = np.random.default_rng(2)
    pictures = {number: chance.integers(0, 256, size, np.uint8) for number, size in ((0, (3, 5)), (7, (120, 1)), (12, (61, 300)))}
    given = {"places": [int(v) for number, ink in pictures.items() for v in (number, *ink.shape)],
             "ink": [int(v) for ink in pictures.values() for v in ink.ravel()]}
    with np.load(io.BytesIO(node("ink", json.dumps(given).encode())), allow_pickle=False) as read:
        assert sorted(read.files) == sorted(map(str, pictures))
        for number, ink in pictures.items():
            assert np.array_equal(read[str(number)], ink)
