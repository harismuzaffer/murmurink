"""The "Paper" menu: how the page looks, that this is remembered, and that the saved picture looks the same."""
import io

import numpy as np
import pytest
from PIL import Image
from playwright.sync_api import expect

from browser_tools import close_menus, open_more, show_in, wait_for_words, wait_until_still
from test_page import BASELINES, WATCH_SETTLED, add_handwriting, shoot, speak

SIZES = [(1634, 925), (1920, 940), (1536, 730), (1440, 780), (1366, 768), (1366, 640), (1280, 720), (1280, 600), (375, 720)]
LOOKS = [
    {},
    {"paper": "wide", "size": 28, "background": "cream", "ink": "black"},
    {"paper": "squared", "size": 7, "background": "grey", "ink": "blue"},
    {"paper": "college", "background": "dark"},
    {"background": "dark", "ink": "blue", "paper": "plain"},
]


def choose(page, **look):
    """Set these things in the "Paper" menu."""
    if not look:
        return
    open_more(page)
    page.locator("#page-settings").click()
    size = look.pop("size", None)
    for setting, value in look.items():
        page.locator(f"#page-menu label:has(input[name={setting}][value={value}])").click()
    if size:  # after the paper, which brings a size of its own
        page.get_by_role("spinbutton").fill(str(size))
    close_menus(page)
    expect(page.locator("#page-menu")).to_be_hidden()


def look_of(page):
    return page.evaluate("""() => {
      const sheet = document.getElementById('sheet');
      const { paper, background, ink } = sheet.dataset;
      return { paper, size: Number(sheet.style.getPropertyValue('--number')), background, ink };
    }""")


@pytest.mark.parametrize("language", ["en", "ar"])
def test_everything_fits_without_scrolling(page, language):
    add_handwriting(page)
    if language == "ar":
        show_in(page, "ar")
    for width, height in SIZES:
        page.set_viewport_size({"width": width, "height": height})
        tall, wide, sheet, lowest = page.evaluate("""() => {
          const root = document.documentElement;
          const bottoms = [...document.querySelectorAll('footer button, footer select, .tools button, #speak')]
            .map((control) => control.getBoundingClientRect().bottom);
          return [root.scrollHeight, root.scrollWidth, document.getElementById('sheet').getBoundingClientRect().width,
                  Math.max(...bottoms)];
        }""")
        assert (tall, wide) == (height, width)
        assert lowest <= height - (4 if width < 700 else 8), (width, height)
        assert sheet <= width


@pytest.mark.parametrize("look", LOOKS[:3])
@pytest.mark.parametrize("width", [1366, 375])
def test_hint_stands_on_the_first_line(page, look, width):
    page.set_viewport_size({"width": width, "height": 720})
    choose(page, **look)
    page.wait_for_timeout(100)
    baseline, first, height, pitch = page.evaluate("""() => {
      const hint = document.getElementById('hint');
      const writing = document.getElementById('writing');
      const mark = document.createElement('span');
      mark.className = 'baseline-mark';
      hint.append(mark);
      const style = getComputedStyle(writing);
      const baseline = mark.getBoundingClientRect().bottom - writing.getBoundingClientRect().top;
      mark.remove();
      const height = hint.clientHeight - parseFloat(style.paddingTop);
      return [baseline, parseFloat(style.getPropertyValue('--first-baseline')), height, parseFloat(style.lineHeight)];
    }""")
    assert abs(baseline - first) < 1
    assert abs(height - pitch) < 1  # one line


@pytest.mark.parametrize("look", LOOKS)
def test_settled_words_stay_and_stand_on_the_lines(page, look):
    add_handwriting(page)
    choose(page, **look)
    page.evaluate(WATCH_SETTLED)
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#page-settings")).to_be_disabled()
    wait_for_words(page, 30)
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()
    assert page.evaluate("window.problems") == []
    first, pitch = page.evaluate("""() => {
      const style = getComputedStyle(document.getElementById('writing'));
      return [parseFloat(style.getPropertyValue('--first-baseline')), parseFloat(style.lineHeight)];
    }""")
    baselines = page.evaluate(BASELINES)
    assert len(baselines) >= 30
    for baseline in baselines:
        assert abs((baseline - first + pitch / 2) % pitch - pitch / 2) < 0.5


@pytest.mark.parametrize("ink", ["standard font", "ink"])
@pytest.mark.parametrize("look", LOOKS)
def test_saved_picture_looks_like_the_screen(page, look, ink):
    if ink == "ink":
        add_handwriting(page)
    choose(page, **look)
    speak(page, 20)
    difference = picture_difference(page)
    print(f"{ink} {look}: mean {difference.mean():.2f}, largest {difference.max():.0f}")
    assert difference.mean() < 3 and np.percentile(difference, 99) < 30


def picture_difference(page):
    """How much the saved picture differs from the screen, for each small part of it."""
    page.mouse.move(5, 5)
    page.evaluate("document.activeElement.blur()")
    page.wait_for_timeout(500)
    screen = Image.open(io.BytesIO(page.locator("#writing").screenshot())).convert("RGB")
    with page.expect_download() as download:
        open_more(page)
        page.locator("#save-picture").click()
    saved = Image.open(download.value.path()).convert("RGB")
    saved = saved.resize((screen.width, round(saved.height * screen.width / saved.width)), Image.Resampling.BOX)
    height = min(saved.height, screen.height) - 2
    # Compared a little blurred: the picture is sharper than the screen, so single edge pixels differ.
    small = (screen.width // 6, height // 6)
    pair = [np.asarray(image.crop((0, 0, screen.width, height)).resize(small, Image.Resampling.BOX), float)
            for image in (screen, saved)]
    return np.abs(pair[0] - pair[1]).max(axis=2)[:, 1:-1]  # the screen's edge may show half a pixel of the desk


def test_choices_are_remembered(page):
    look = {"paper": "narrow", "size": 9, "background": "cream", "ink": "black"}
    choose(page, **look)
    assert look_of(page) == look
    page.reload()
    assert look_of(page) == look
    page.locator("#page-settings").click()
    expect(page.get_by_role("radio", name="Cream")).to_be_checked()


@pytest.mark.parametrize("stored", ["{broken", "null", "[]", '{"size": "huge", "ink": "blue"}'])
def test_damaged_memory(page, stored):
    page.evaluate("(stored) => localStorage.setItem('khatt-page', stored)", stored)
    page.reload()
    assert look_of(page)["size"] == 18 and look_of(page)["paper"] == "normal"
    speak(page, 3)


def test_full_storage(page):
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new DOMException('full', 'QuotaExceededError') } }")
    choose(page, background="dark")
    assert look_of(page)["background"] == "dark"
    expect(page.locator("#message")).to_contain_text("could not remember it")


def test_menu_by_keyboard(page):
    page.locator("#page-settings").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.get_by_role("radio", name="Normal").first).to_be_focused()
    page.keyboard.press("ArrowRight")
    assert look_of(page)["paper"] == "college"
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    assert look_of(page)["size"] == 15
    page.keyboard.press("Tab")
    page.keyboard.press("ArrowUp")
    assert look_of(page)["size"] == 16
    page.keyboard.press("Escape")
    expect(page.locator("#page-menu")).to_be_hidden()
    expect(page.locator("#page-settings")).to_be_focused()


@pytest.mark.parametrize("width, height", [(1366, 600), (375, 720), (375, 560)])
def test_menu_in_arabic_stays_in_the_window(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    show_in(page, "ar")
    open_more(page)
    page.locator("#page-settings").click()
    wait_until_still(page)
    box = page.locator("#page-menu").bounding_box()
    assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height
    page.locator("#page-menu").get_by_text("داكن").click()
    expect(page.locator("#page-menu .on-dark")).to_be_visible()
    shoot(page, f"menu_arabic_{width}x{height}")
