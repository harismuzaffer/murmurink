"""Learning a handwriting with the native engine: the same hand as Python, the same problems, and it can be stopped.

The pages are made from the app's base font, so no real person's writing is needed. Python unpacks the photos, because Node
cannot; everything after that is the app's own code. One full learning takes about half a minute."""
import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from khatt.handwriting import PageProblem, imitation
from khatt.server.uploads import decode_page
from tests.handwriting.make_page import TEXT, make_page, rule_page

HERE = Path(__file__).parent
BUILT = HERE.parents[2] / "android" / "engine" / "build"
pytestmark = pytest.mark.skipif(not (BUILT / "khatt-engine").exists() or not (BUILT / "models" / "learning-reader.bin").exists(),
                                reason="not built: uv run python android/engine/build.py")

OTHER_TEXT = """كتب الطالب درسا طويلا في المدرسة
ثم شرب قهوة ساخنة مع خبز ولبن
وعاد إلى البيت قبل غروب الشمس"""
GREY_LEVELS, COST = 2, 0.05  # as in tests/engine/test_learning.py, where the reasons are


def photo(grey: np.ndarray) -> bytes:
    """A picture file."""
    out = io.BytesIO()
    Image.fromarray(grey).save(out, "PNG")
    return out.getvalue()


def learn(folder: Path, pages: list[np.ndarray], texts: list[str], *stop: str) -> dict:
    """Learn with the native engine; its files are then in `folder`."""
    given = []
    for number, (grey, text) in enumerate(zip(pages, texts, strict=True)):
        file, rows = folder / f"{number}.png", folder / f"{number}.grey"
        file.write_bytes(photo(grey))
        rows.write_bytes(decode_page(file.read_bytes(), number + 1).tobytes())
        given.append({"file": str(file), "grey": str(rows), "height": grey.shape[0], "width": grey.shape[1], "text": text})
    result = subprocess.run(["node", str(HERE / "learn.mjs"), str(folder), *stop], input=json.dumps(given), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def samples_of(folder: Path) -> tuple[dict, list[tuple]]:
    profile = json.loads((folder / "profile.json").read_text("utf-8"))
    with np.load(folder / "ink.npz", allow_pickle=False) as file:
        inks = dict(file)
    return profile, [((sample["letters"], sample["entry"], sample["exit"]), inks.get(str(i), np.zeros((0, 0), np.uint8)), sample["cost"])
                     for i, sample in enumerate(profile["samples"])]


def is_same(sample: tuple, other: tuple) -> bool:
    (what, ink, cost), (other_what, other_ink, other_cost) = sample, other
    return (what == other_what and ink.shape == other_ink.shape and abs(cost - other_cost) <= COST
            and np.abs(ink.astype(int) - other_ink).max(initial=0) <= GREY_LEVELS)


def test_the_same_hand_as_python(tmp_path):
    pages, texts = [rule_page(make_page()).astype(np.uint8), make_page(OTHER_TEXT).astype(np.uint8)], [TEXT, ""]
    mine, theirs = tmp_path / "native", tmp_path / "python"
    mine.mkdir()
    theirs.mkdir()
    result = learn(mine, pages, texts)
    assert "problem" not in result, result
    assert result["progress"] == sorted(result["progress"]) and result["progress"][-1] == 1
    imitation.learn([decode_page(photo(page), 1) for page in pages], texts, lambda _: None).save(theirs)
    (got, samples), (expected, left) = samples_of(mine), samples_of(theirs)
    for name in ("version", "stroke", "line_height", "darkness", "font_size", "sway"):
        assert got[name] == pytest.approx(expected[name]), name
    assert got["gaps"] == expected["gaps"]
    assert len(samples) == len(left)
    for sample in samples:
        twin = next((other for other in left if is_same(sample, other)), None)
        assert twin, f"only the native engine has this sample of {sample[0]}"
        left = [other for other in left if other is not twin]
    repairs, wanted = got["repairs"].keys(), expected["repairs"].keys()
    assert len(repairs ^ wanted) <= 0.1 * len(wanted), repairs ^ wanted
    print(f"{result['ms'] / 1000:.0f} s, {len(samples)} samples, {len(repairs ^ wanted)} of {len(wanted)} repairs differ")


def test_problems_have_the_codes_of_the_server(tmp_path):
    refused = {"blank_page": (np.full((900, 1200), 240, np.uint8), ""),
               "text_mismatch": (make_page().astype(np.uint8), OTHER_TEXT + "\n" + OTHER_TEXT),
               "unreadable_page": (make_page("ذهب نوح").astype(np.uint8), "")}
    for code, (grey, text) in refused.items():
        with pytest.raises(PageProblem) as problem:
            imitation.learn([decode_page(photo(grey), 1)], [text], lambda _: None)
        result = learn(tmp_path, [make_page().astype(np.uint8), grey], [TEXT, text])
        assert (result["problem"], result["page"]) == (problem.value.code, 2), code


ENGLISH = """Dear grandmother, thank you for the lovely
parcel that arrived on Tuesday morning. The
blue scarf is so warm and it fits me well.
Last week we went to the market with Anna
and bought apples, bread and some cheese.
The weather has been cold but the sun came"""


def english_page(font: str = "caveat", turns: int = 0) -> np.ndarray:
    """A page in Latin handwriting letters."""
    page = Image.new("L", (1500, 900), 235)
    letters = ImageFont.truetype(str(HERE.parents[2] / "web" / "fonts" / f"{font}.woff2"), 62)
    ImageDraw.Draw(page).multiline_text((80, 60), ENGLISH, fill=45, font=letters, spacing=40)
    return np.rot90(np.asarray(page), turns).copy()


@pytest.mark.parametrize(("font", "turns"), [("caveat", 0), ("mynerve", 0), ("homemade-apple", 1)])
def test_an_english_page_is_refused_early(tmp_path, font, turns):
    """The reader knows Latin letters, but only Arabic ones can be learned."""
    result = learn(tmp_path, [english_page(font, turns)], [""])
    assert (result["problem"], result["page"]) == ("unreadable_page", 1)
    assert result["progress"] == sorted(result["progress"])
    lines_read = len([share for share in result["progress"] if share > 0.05])  # one step for each, after the cleaning
    if not turns: # a sideways page is tried in other directions first
        assert lines_read <= 5


def test_arabic_with_some_english_is_still_accepted(tmp_path):
    """A page of both, half of its lines each: as many Latin letters as Arabic ones are no reason to refuse it."""
    arabic, english = make_page().astype(np.uint8), english_page()[:320]
    page = np.vstack([arabic, english])
    result = learn(tmp_path, [page], [""])
    assert "problem" not in result, result


@pytest.mark.parametrize("share", ["0.001", "0.02", "0.32"])
def test_learning_can_be_stopped(tmp_path, share):
    result = learn(tmp_path, [make_page().astype(np.uint8)], [TEXT], share)
    assert result["message"] == "stopped by the user"
    assert result["progress"][-1] < 0.35 and not (tmp_path / "ink.npz").exists()
    print(f"the thread ended {result['endedAfter']:.0f} ms later")
