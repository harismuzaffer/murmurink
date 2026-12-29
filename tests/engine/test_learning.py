"""Learning exists twice, in Python and in Rust for the browser (browser/learning/). Both must learn the same hand.

Runs in Firefox, with the files of browser/learning/build.py. The pages are made from the app's base font, so no real
person's writing is needed. One full learning takes about a minute."""
import asyncio
import base64
import io
import json
import os
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from khatt.handwriting import PageProblem, imitation
from khatt.server.uploads import decode_page
from test_learning_browser import FILES, learning_page
from tests.handwriting.make_page import TEXT, make_page, rule_page

pytestmark = pytest.mark.skipif(not (FILES / "manifest.json").exists(),
                                reason="Run once: uv run python browser/learning/build.py")

OTHER_TEXT = """كتب الطالب درسا طويلا في المدرسة
ثم شرب قهوة ساخنة مع خبز ولبن
وعاد إلى البيت قبل غروب الشمس"""
SIDEWAYS = 6  # the EXIF number of a photo that must be turned by a quarter to the right
MINUTE = 60_000  # ms
GREY_LEVELS = 2  # of 255: resizing a photo is rounded a little differently
COST = 0.05  # allowed difference; costs are sums of certainties, and the browser's reader has 16-bit weights


def photo(grey: np.ndarray, form: str = "JPEG", sideways: bool = False) -> bytes:
    """A picture file as a phone writes it."""
    picture, exif = Image.fromarray(grey).convert("RGB"), Image.Exif()
    if sideways:
        picture = picture.transpose(Image.Transpose.ROTATE_90)
        exif[0x0112] = SIDEWAYS
    out = io.BytesIO()
    picture.save(out, form, quality=92, exif=exif)
    return out.getvalue()


def learned_by_python(pages: list[bytes], texts: list[str], folder) -> None:
    imitation.learn([decode_page(page, 1) for page in pages], texts, lambda _: None).save(folder)


def read(folder) -> tuple[dict, dict]:
    with np.load(folder / "ink.npz", allow_pickle=False) as inks:
        return json.loads((folder / "profile.json").read_text("utf-8")), dict(inks)


async def test_the_same_hand_as_python(tmp_path):
    pages = [photo(rule_page(make_page()), sideways=True), photo(make_page(OTHER_TEXT), "WEBP")]
    texts = [TEXT, ""]  # the app reads the second page by itself
    async with learning_page() as page:
        # The recogniser's files are in the same browser, and must survive.
        await page.page.evaluate("async () => (await caches.open('khatt-engine')).put('/engine-files/ar.0.gz', new Response('speech'))")
        result = await page.learn(pages, texts)
        kept_files = await page.page.evaluate("async () => (await (await caches.open('khatt-engine')).keys()).length")
        assert kept_files == 1
    assert "profile" in result, result.get("message")
    assert result["helpers"] > 0
    shares = [share for share, _ in result["progress"]]
    assert shares == sorted(shares) and shares[-1] == 1

    mine, theirs = tmp_path / "browser", tmp_path / "python"
    mine.mkdir()
    theirs.mkdir()
    (mine / "profile.json").write_bytes(base64.b64decode(result["profile"]))
    (mine / "ink.npz").write_bytes(base64.b64decode(result["ink"]))
    learned_by_python(pages, texts, theirs)
    (got, ink), (expected, expected_ink) = read(mine), read(theirs)
    for name in ("version", "stroke", "line_height", "darkness", "font_size", "gaps", "sway"):
        assert got[name] == (expected[name] if name == "gaps" else pytest.approx(expected[name])), name
    samples, left = samples_of(got, ink), samples_of(expected, expected_ink)
    assert len(samples) == len(left)
    for sample in samples:
        twin = next((other for other in left if is_same(sample, other)), None)
        assert twin, f"only the browser has this sample of {sample[0]}"
        left = [other for other in left if other is not twin]
    # A repair is kept if the reader likes the word better with it. Where it is undecided, the 16-bit weights can tip it.
    repairs, wanted = got["repairs"].keys(), expected["repairs"].keys()
    assert len(repairs ^ wanted) <= 0.1 * len(wanted), repairs ^ wanted

    hand, other = imitation.load(mine), imitation.load(theirs)
    for word in ("سلام", "مدرسة", "2026"):
        assert hand.draw_word(word, 0).width == other.draw_word(word, 0).width, word


def samples_of(profile: dict, inks: dict) -> list[tuple]:
    return [((sample["letters"], sample["entry"], sample["exit"]), inks.get(str(i), np.zeros((0, 0), np.uint8)), sample["cost"])
            for i, sample in enumerate(profile["samples"])]


def is_same(sample: tuple, other: tuple) -> bool:
    (what, ink, cost), (other_what, other_ink, other_cost) = sample, other
    return (what == other_what and ink.shape == other_ink.shape and abs(cost - other_cost) <= COST
            and np.abs(ink.astype(int) - other_ink).max(initial=0) <= GREY_LEVELS)


async def test_problems_have_the_codes_of_the_server():
    good, noise = photo(make_page()), np.random.default_rng(1).integers(0, 255, (900, 900), np.uint8)
    refused = {
        "blank_page": (np.full((900, 1200), 240, np.uint8), ""),
        "text_mismatch": (make_page(), OTHER_TEXT + "\n" + OTHER_TEXT),
        "unreadable_page": (make_page("ذهب نوح"), ""),
        "other": (noise, ""),
    }
    async with learning_page() as page:
        for code, (grey, text) in refused.items():
            with pytest.raises(PageProblem) as problem:
                imitation.learn([decode_page(photo(grey), 1)], [text], lambda _: None)
            result = await page.learn([good, photo(grey)], [TEXT, text])
            assert (result.get("problem"), result.get("page")) == (problem.value.code, 2), code
        assert (await page.learn([]))["problem"] == "no_pages"
        assert (await page.learn([good] * 6))["problem"] == "too_many_pages"
        cut = await page.learn([good, good[:len(good) // 2]])
        assert (cut["problem"], cut["page"]) == ("damaged_picture", 2)


async def test_an_english_page_is_refused_early():
    """The reader knows Latin letters, but only Arabic ones can be learned. The server does not have this check yet."""
    font = Path(__file__).parents[2] / "web" / "fonts" / "caveat.woff2"
    page = Image.new("L", (1500, 900), 235)
    text = "Dear grandmother, thank you for the lovely\n" * 7
    ImageDraw.Draw(page).multiline_text((80, 60), text, fill=45, font=ImageFont.truetype(str(font), 62), spacing=40)
    async with learning_page() as learning:
        result = await learning.learn([photo(np.asarray(page))], [""])
    assert (result.get("problem"), result.get("page")) == ("unreadable_page", 1)
    assert len([share for share, _ in result["progress"] if share > 0.05]) <= 5  # one step for each line that was read


async def test_learning_can_be_stopped_and_needs_no_shared_memory():
    async with learning_page(isolated=False) as page:
        result = await page.learn([photo(make_page())], [TEXT], stop_after=0.32)
        assert result["problem"] is None and result["message"] == "stopped by the user"
        assert result["progress"][-1][0] < 0.35


async def test_the_page_for_phones():
    async with learning_page() as learning:
        page = learning.page
        problems = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        await page.set_viewport_size({"width": 390, "height": 844})
        await page.goto(page.url + "static/engine/learning/test.html")

        # The browser closing the page is all that shows a lack of memory. The next visit must say so.
        await page.click("#sample")
        while await page.evaluate("document.querySelector('#progress').value") < 0.01:
            assert await page.text_content("#problem") == ""
            await asyncio.sleep(0.2)
        await page.reload()
        assert "ended at" in await page.text_content("#problem")

        await page.set_input_files("#files", {"name": "page.heic", "mimeType": "image/heic", "buffer": b"\0\0\0\x18ftypheic" + bytes(100)})
        await page.locator("#problem", has_text="HEIC").wait_for()

        await page.click("#sample")
        await page.wait_for_selector("#result:not([hidden]), #problem:not(:empty)", timeout=5 * MINUTE)
        assert await page.text_content("#problem") == ""
        assert await page.locator("#words img").count() == 7
        assert await page.evaluate("[...document.querySelectorAll('#words img')].every((image) => image.naturalWidth > 0)")
        print(await page.locator("#numbers").inner_text())
        if folder := os.environ.get("KHATT_SCREENSHOTS"):
            await page.screenshot(path=f"{folder}/learning-test.png", full_page=True)
        assert problems == []
