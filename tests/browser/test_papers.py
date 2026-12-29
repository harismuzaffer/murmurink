"""The notebook papers and the number for the size of the writing, in the "Paper" menu."""
import io
import json

import numpy as np
import pytest
from PIL import Image
from playwright.sync_api import expect

from browser_tools import close_menus, open_more, show_in, wait_until_still
from scripted_server import Speaker, kept_text, with_harakat, write
from test_page import add_handwriting, shoot
from test_page_look import choose, look_of, picture_difference
from test_speech_options import pick

PAPERS = {"wide": (8.7, 19), "normal": (8, 18), "college": (7.1, 16), "narrow": (6.35, 14), "squared": (5, 11)}
MEASURE = """() => {
  const style = getComputedStyle(document.getElementById('writing'));
  return [parseFloat(style.lineHeight), parseFloat(style.fontSize) / 0.42];
}"""
SCREENS = [(1366, 768), (375, 720)]
TOO_BIG = "too big for the lines"


def open_paper_menu(page):
    open_more(page)
    page.locator("#page-settings").click()
    wait_until_still(page)


def press_paper(page, paper):
    page.locator(f"#page-menu label:has([value={paper}])").click()


def number(page):
    return page.get_by_role("spinbutton")


def less(page):
    return page.locator("#page-menu .number button").first


def more(page):
    return page.locator("#page-menu .number button").last


# --- Papers

@pytest.mark.parametrize("width, height", SCREENS)
def test_a_paper_brings_its_lines_and_a_size_that_fits(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    usual, _ = page.evaluate(MEASURE)
    open_paper_menu(page)
    for paper in ["wide", "college", "narrow", "squared", "normal"]:
        millimetres, size = PAPERS[paper]
        press_paper(page, paper)
        expect(number(page)).to_have_value(str(size))
        pitch, _ = page.evaluate(MEASURE)
        assert abs(pitch - usual * millimetres / 8) <= 1, paper
        expect(page.locator("#page-menu")).not_to_contain_text(TOO_BIG)
    press_paper(page, "squared")
    press_paper(page, "plain")
    expect(number(page)).to_have_value("11")  # plain paper fits every size
    small, _ = page.evaluate(MEASURE)
    number(page).fill("28")
    assert page.evaluate(MEASURE)[0] > 2 * small
    expect(page.locator("#page-menu")).not_to_contain_text(TOO_BIG)


def test_too_big_writing_makes_the_lines_wider(page):
    open_paper_menu(page)
    press_paper(page, "narrow")
    lines, _ = page.evaluate(MEASURE)
    less(page).click()
    assert page.evaluate(MEASURE)[0] == lines  # smaller writing leaves the lines as they are
    more(page).click()
    before = more(page).bounding_box()
    more(page).click()
    pitch, size = page.evaluate(MEASURE)
    assert pitch > lines and abs(pitch - 0.82 * size) < 1  # just enough
    expect(page.locator("#page-menu")).to_contain_text(TOO_BIG)
    assert more(page).bounding_box() == before  # nothing moves under the finger
    less(page).click()
    assert page.evaluate(MEASURE)[0] == lines
    expect(page.locator("#page-menu")).not_to_contain_text(TOO_BIG)


def test_urdu_gets_a_size_that_fits_nastaliq(page):
    Speaker(page, languages=["ar", "en", "ur"])
    pick(page, "language", "ur")
    open_paper_menu(page)
    expect(page.locator("#page-menu")).to_contain_text(TOO_BIG)  # so far the page only had wider lines
    press_paper(page, "wide")
    pitch, size = page.evaluate(MEASURE)
    assert pitch == 64 and pitch >= 1.12 * size - 1
    expect(page.locator("#page-menu")).not_to_contain_text(TOO_BIG)


def test_urdu_lines_are_still_high_after_a_reload(page):
    Speaker(page, languages=["ar", "ur"])
    usual, _ = page.evaluate(MEASURE)
    write(page, "آج صبح میں لائبریری گئی")
    kept_text(page)
    high, _ = page.evaluate(MEASURE)
    assert high > usual
    page.reload()
    expect(page.locator("#writing .word")).to_have_count(5)
    assert page.evaluate(MEASURE)[0] == high


def test_the_margin_is_where_the_writing_starts(page):
    place = """() => {
      const writing = document.getElementById('writing');
      return parseFloat(getComputedStyle(writing, '::after').left) / writing.offsetWidth;
    }"""
    Speaker(page, languages=["ar", "en"])
    choose(page, paper="college")
    assert page.evaluate(place) > 0.9
    pick(page, "language", "en")
    assert page.evaluate(place) < 0.1
    write(page, "ذهبت إلى البحر\nThen home")
    assert page.evaluate(place) > 0.9  # the first line counts, whatever follows


# --- The number

def test_the_number_has_limits(page):
    open_paper_menu(page)
    for typed, kept in [("3", 7), ("99", 28), ("12", 12), ("٢٠", 20), ("۹", 9), ("abc", 9), ("", 9)]:
        number(page).fill(typed)
        number(page).press("Enter")
        assert look_of(page)["size"] == kept, typed
        expect(number(page)).to_have_value(str(kept))
    number(page).fill("28")
    number(page).press("Enter")
    expect(more(page)).to_have_attribute("aria-disabled", "true")
    more(page).click(force=True)
    assert look_of(page)["size"] == 28
    page.reload()
    assert look_of(page)["size"] == 28


def test_holding_a_button_goes_on(page):
    open_paper_menu(page)
    less(page).click()
    expect(number(page)).to_have_value("17")  # a short press is one step
    less(page).hover()
    page.mouse.down()
    page.wait_for_timeout(700)
    page.mouse.up()
    held = look_of(page)["size"]
    assert held <= 15
    page.wait_for_timeout(300)
    assert look_of(page)["size"] == held  # and it ends with the press
    page.mouse.down()
    page.wait_for_timeout(2500)
    page.mouse.up()
    expect(number(page)).to_have_value("7")
    more(page).click()
    expect(number(page)).to_have_value("8")


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("width, height", SCREENS)
def test_the_controls_can_be_hit_and_read(page, width, height, language):
    page.set_viewport_size({"width": width, "height": height})
    if language == "ar":
        show_in(page, "ar")
    open_paper_menu(page)
    number(page).fill("28")
    number(page).press("Enter")
    for one in page.locator("#page-menu label, #page-menu .number button, #page-menu .number input").all():
        box = one.bounding_box()
        assert box["width"] >= 44 and box["height"] >= 44
        assert box["x"] >= 0 and box["x"] + box["width"] <= width
    cut = page.evaluate("""() => [...document.querySelectorAll('#page-menu span, #page-menu .number p')].filter((one) =>
      one.scrollWidth > one.clientWidth + 2 || one.scrollHeight > one.clientHeight + 10) // Arabic letters reach a little out
      .map((one) => [one.textContent, one.scrollWidth, one.clientWidth, one.scrollHeight, one.clientHeight])""")
    shoot(page, f"papers_{language}_{width}")
    assert cut == []
    expect(number(page)).to_have_value("٢٨" if language == "ar" else "28")


# --- What was chosen before there were papers

# The height of a line in pixels and the size of the writing that the old page had, on a desktop and on a phone.
BEFORE = [
    ({"size": "medium", "spacing": "normal", "paper": "lined"}, (59, 72), (46, 56)),
    ({"size": "small", "spacing": "normal", "paper": "lined"}, (46, 56), (36, 44)),
    ({"size": "large", "spacing": "normal", "paper": "lined"}, (75, 92), (59, 72)),
    ({"size": "medium", "spacing": "wide", "paper": "lined"}, (72, 72), (56, 56)),
    ({"size": "small", "spacing": "wide", "paper": "plain"}, (56, 56), (44, 44)),
    ({"size": "large", "spacing": "wide", "paper": "plain"}, (92, 92), (72, 72)),
    ({"size": "small", "spacing": "normal", "paper": "plain"}, (46, 56), (36, 44)),
]


@pytest.mark.parametrize("stored, desktop, phone", BEFORE)
def test_the_page_looks_as_before_the_update(page, stored, desktop, phone):
    page.evaluate("(stored) => localStorage.setItem('khatt-page', stored)", json.dumps(stored | {"background": "cream", "ink": "blue"}))
    page.reload()
    look = look_of(page)
    assert (look["paper"], look["background"], look["ink"]) == ("plain" if stored["paper"] == "plain" else "normal", "cream", "blue")
    for (width, height), wanted in zip(SCREENS, (desktop, phone)):
        page.set_viewport_size({"width": width, "height": height})
        assert page.evaluate(MEASURE) == pytest.approx(wanted, abs=0.1)
    choose(page, background="white")  # stored in the new form
    page.reload()
    assert page.evaluate(MEASURE) == pytest.approx(phone, abs=0.1)


@pytest.mark.parametrize("size", ["small", "medium", "large"])
def test_tight_lines_stay_and_the_writing_fits_them(page, size):
    """The old "tight" let harakat run into the line above, so here the writing becomes smaller instead."""
    page.evaluate("(stored) => localStorage.setItem('khatt-page', stored)", json.dumps({"size": size, "spacing": "tight", "paper": "lined"}))
    page.reload()
    old = {"small": 56, "medium": 72, "large": 92}[size]
    pitch, now = page.evaluate(MEASURE)
    assert abs(pitch - 0.72 * old) <= 1 and 0.85 * old < now < old


# --- Lines do not run into each other

def reach(page, text, paper, size):
    """The rows of ink above and below the baseline of a single line, in parts of the distance between lines."""
    choose(page, paper=paper, size=size, ink="black")
    page.locator("#writing").click()
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    page.keyboard.type(text)
    page.evaluate("Promise.all([document.fonts.ready, ...[...document.images].map((one) => one.decode())])")
    page.wait_for_timeout(500)
    page.evaluate("document.activeElement.blur()")
    page.mouse.move(5, 5)
    page.wait_for_timeout(400)
    first, pitch = page.evaluate("""() => {
      const style = getComputedStyle(document.getElementById('writing'));
      return [parseFloat(style.getPropertyValue('--first-baseline')), parseFloat(style.lineHeight)];
    }""")
    picture = np.asarray(Image.open(io.BytesIO(page.locator("#writing").screenshot())).convert("L"), float)
    rows = np.flatnonzero((picture < 110).sum(axis=1))
    baseline = first + 2 * pitch
    return (baseline - rows[0]) / pitch, (rows[-1] - baseline) / pitch


@pytest.mark.parametrize("size", [7, 18, 28])
@pytest.mark.parametrize("writing", ["ink", "font", "nastaliq"])
def test_a_line_stays_clear_of_the_one_above(page, writing, size):
    text = {"ink": "ذهبنا إلى أحمد", "font": "ذهبنا إلى أحمد", "nastaliq": "آج صبح لائبریری پہنچی"}[writing]
    if writing != "nastaliq":
        text = " ".join(with_harakat(word) for word in text.split())
    if writing == "ink":
        add_handwriting(page)
    if writing == "nastaliq":
        Speaker(page, languages=["ar", "ur"])
        pick(page, "language", "ur")
    above, below = reach(page, text, "plain", size)  # the lines are as near to each other as they ever are
    print(f"\n{writing} {size}: {above:.2f} above, {below:.2f} below the line")
    assert above + below <= 1


# --- The saved picture

@pytest.mark.parametrize("language", ["ar", "en"])
@pytest.mark.parametrize("paper", ["wide", "narrow", "squared"])
@pytest.mark.parametrize("width, height", SCREENS)
def test_the_picture_has_the_same_paper(page, paper, language, width, height):
    page.set_viewport_size({"width": width, "height": height})
    choose(page, paper=paper)
    write(page, {"ar": "ذهبنا إلى البحر\nثم عدنا إلى البيت", "en": "Dear grandmother\nthis is my letter"}[language])
    difference = picture_difference(page)
    print(f"{paper} {language} {width}: mean {difference.mean():.2f}")
    assert difference.mean() < 3


def test_small_writing_is_saved_sharp(page):
    choose(page, paper="squared", size=7)
    write(page, "ذهبنا إلى البحر")
    with page.expect_download() as download:
        page.get_by_role("button", name="Save picture").click()
    width = page.locator("#writing").evaluate("(one) => one.offsetWidth")
    assert Image.open(download.value.path()).width >= 2.9 * width
