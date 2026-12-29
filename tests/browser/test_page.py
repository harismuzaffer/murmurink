"""The full flow in a real Firefox."""
import os
import re
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import expect

from browser_tools import OWN, add_button, choose_handwriting, open_handwritings, open_more, show_in, wait_for_words

SHOTS = Path(os.environ.get("KHATT_SHOTS", Path(__file__).parent / "screenshots"))
PROJECT = Path(__file__).resolve().parents[2]
WRITERS = PROJECT / "testdata" / "handwriting"

STOPPED = "Click a word to correct it, or click anywhere and type."

# Notes every change to a word that was already settled, and every settled word that moves.
WATCH_SETTLED = """() => {
  window.problems = [];
  const places = new Map();
  // Settled, and showing its final text (the picture may still be loading when a word settles).
  const isSettled = (word) => !word.classList.contains("newest")
    && word.dataset.text === (word.querySelector("img")?.alt ?? word.textContent);
  new MutationObserver((changes) => {
    for (const { target } of changes) {
      const word = target.closest(".word");
      if (places.has(word)) problems.push(`redrawn: ${word.dataset.text}`);
    }
  }).observe(document.getElementById("writing"), { subtree: true, childList: true });
  const check = () => {
    for (const word of document.querySelectorAll("#writing .word")) {
      const place = `${word.offsetLeft},${word.offsetTop},${word.offsetWidth}`;
      if (places.has(word) && places.get(word) !== place) problems.push(`moved: ${word.dataset.text}`);
      if (isSettled(word)) places.set(word, place);
    }
    requestAnimationFrame(check);
  };
  check();
}"""

BASELINES = """() => {
  const top = document.getElementById("writing").getBoundingClientRect().top;
  return [...document.querySelectorAll("#writing .word img")].map((picture) => {
    const box = picture.getBoundingClientRect();
    return box.bottom + parseFloat(getComputedStyle(picture).marginBottom) - top;
  });
}"""


def shoot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=SHOTS / f"{name}.png")


def speak(page, words=8):
    """Speak until this many words are on the page, then stop."""
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, words)
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()


def add_handwriting(page, name="My pen"):
    add_button(page).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    page.get_by_label("Name").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#message")).to_contain_text(name)


def test_live_text_in_the_standard_font(page):
    shoot(page, "desktop_empty")
    page.evaluate(WATCH_SETTLED)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 22)
    expect(page.get_by_role("button", name="Stop")).to_be_visible()  # words came before stopping
    assert page.locator(".word.newest").count() in (2, 3)
    shoot(page, "desktop_standard_live")
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_have_text(STOPPED)
    assert page.locator(".word.newest").count() == 0
    assert page.evaluate("problems") == []


def test_live_text_in_ink(page):
    add_handwriting(page)
    page.evaluate(WATCH_SETTLED)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 26)
    shoot(page, "desktop_ink_live")
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_have_text(STOPPED)
    words = page.locator("#writing .word").count()
    expect(page.locator("#writing .word img")).to_have_count(words)
    assert page.evaluate("problems") == []
    # All words stand on evenly spaced baselines.
    lines = sorted({round(baseline) for baseline in page.evaluate(BASELINES)})
    lines = [line for i, line in enumerate(lines) if i == 0 or line - lines[i - 1] > 1]
    assert len(lines) >= 2
    assert all(abs(below - above - 59) <= 1 for above, below in zip(lines, lines[1:]))


def test_long_text_is_followed_until_the_user_scrolls_up(page):
    page.set_viewport_size({"width": 390, "height": 560})
    page.get_by_role("button", name="Start speaking").click()
    at_end = "(() => { const s = sheet; return s.scrollHeight - s.clientHeight - s.scrollTop < 2 })()"
    while page.evaluate("sheet.scrollTop") <= 100:
        page.wait_for_timeout(50)
    assert page.evaluate(at_end)
    page.evaluate("sheet.scrollTop = 0")
    count = page.locator("#writing .word").count()
    wait_for_words(page, count + 6)
    assert page.evaluate("sheet.scrollTop") == 0
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()


def test_correcting_a_word_updates_its_ink(page):
    add_handwriting(page)
    speak(page)
    second = page.locator("#writing .word").nth(1)
    old = second.locator("img").get_attribute("src")
    others = page.locator("#writing .word").nth(2).locator("img").get_attribute("src")
    second.click()
    shoot(page, "desktop_correcting")
    page.keyboard.type("مرحبا")
    page.keyboard.press("Enter")
    expect(second.locator("img")).to_have_attribute("alt", "مرحبا")
    assert second.locator("img").get_attribute("src") != old
    assert page.locator("#writing .word").nth(2).locator("img").get_attribute("src") == others
    # With the keyboard only: add two words behind it, then delete the last one again.
    count = page.locator("#writing .word").count()
    page.keyboard.type(" يا صديقي")
    expect(page.locator("#writing .word")).to_have_count(count + 2)
    page.keyboard.press("Control+Backspace")
    page.keyboard.press("Backspace")
    expect(page.locator("#writing .word")).to_have_count(count + 1)
    expect(page.locator("#writing .word").nth(2).locator("img")).to_have_attribute("alt", "يا")
    assert page.locator("#writing .word").nth(3).locator("img").get_attribute("src") == others


def test_switching_handwriting_and_speaking_again(page):
    speak(page, 5)
    before = page.locator("#writing .word").count()
    add_handwriting(page)
    expect(page.locator("#writing .word img")).to_have_count(before)
    choose_handwriting(page)
    expect(page.locator("#writing .word img")).to_have_count(0)
    choose_handwriting(page, "My pen")
    speak(page, before + 4)
    assert page.locator("#writing .word").count() >= before + 4  # added after the earlier text
    page.reload()
    expect(page.locator("#hand-name")).to_have_text("My pen")


def test_copy_picture_clear_and_undo(page, tmp_path):
    add_handwriting(page)
    speak(page)
    text = " ".join(word.get_attribute("data-text") for word in page.locator("#writing .word").all())
    page.evaluate("() => { navigator.clipboard.writeText = async (text) => { window.copied = text } }")
    page.get_by_role("button", name="Copy text").click()
    expect(page.locator("#message")).to_have_text("Text copied.")
    assert page.evaluate("copied") == text
    # Half ink, half standard font, to check both in the saved picture.
    page.evaluate("() => { window.fetch = async () => { throw new TypeError('offline') } }")
    page.locator("#writing .word").nth(3).click()
    page.keyboard.type("تصحيح")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    with page.expect_download() as download:
        page.get_by_role("button", name="Save picture").click()
    SHOTS.mkdir(parents=True, exist_ok=True)
    download.value.save_as(SHOTS / "saved_page.png")
    picture = Image.open(SHOTS / "saved_page.png").convert("L")
    darkest, lightest = picture.getextrema()
    assert picture.width > 1500 and darkest < 80 and lightest > 250
    page.get_by_role("button", name="Clear").click()
    expect(page.locator("#writing .word")).to_have_count(0)
    page.get_by_role("button", name="Undo", exact=True).click()
    assert page.locator("#writing .word").count() == len(text.split())


def test_add_dialog_with_own_text_and_bad_pages(page):
    add_button(page).click()
    shoot(page, "desktop_add_dialog")
    photos = page.locator("#photos")
    problem = page.locator("#add-dialog .problem")
    learn = page.get_by_role("button", name="Learn my handwriting")
    expect(learn).to_be_disabled()
    for file, message in [("blank.png", "No handwriting was found"), ("corrupt.jpg", "not a picture"),
                          ("truncated.png", "damaged"), ("empty.png", "empty"), ("modern_2_lowres.jpg", "too small")]:
        photos.set_input_files(WRITERS / "bad" / file)
        learn.click()
        expect(problem).to_contain_text(message)
        page.get_by_role("button", name=re.compile("Remove")).click()
    shoot(page, "desktop_bad_page")
    photos.set_input_files(WRITERS / "modern_2" / "source_1.png")
    page.get_by_label("This page says").select_option(label="Something else")
    learn.click()
    expect(problem).to_contain_text("Page 1: Write down what this page says")
    page.get_by_label("Type exactly").fill("نص الصفحة")
    shoot(page, "desktop_own_text")
    learn.click()
    expect(page.get_by_role("progressbar")).to_be_visible()
    shoot(page, "desktop_learning")
    page.get_by_role("button", name="Cancel").click()
    expect(page.get_by_label("Type exactly")).to_have_value("نص الصفحة")  # nothing typed is lost
    learn.click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    shoot(page, "desktop_preview")
    page.keyboard.press("Escape")
    expect(page.locator(OWN)).to_have_count(0)


def test_rename_and_delete(page, server):
    add_handwriting(page)
    open_handwritings(page)
    page.locator("#manage").click()
    page.get_by_role("button", name="Rename: My pen").click()
    page.keyboard.type("Blue pen")
    page.keyboard.press("Enter")
    expect(page.locator("#hand-name")).to_have_text("Blue pen")
    page.get_by_role("button", name="Delete: Blue pen").click()
    shoot(page, "desktop_delete")
    page.get_by_role("button", name="Keep it").click()
    expect(page.locator(OWN)).to_have_count(1)
    page.get_by_role("button", name="Delete: Blue pen").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.locator("#saved")).to_contain_text("No handwriting is saved yet")
    expect(page.locator(OWN)).to_have_count(0)
    assert [path.name for path in (server.data / "handwritings").iterdir()] == []


@pytest.mark.parametrize("name, message", [
    ("NotAllowedError", "blocked the microphone"), ("NotFoundError", "No microphone was found"),
    ("NotReadableError", "Another program"),
])
def test_microphone_problems(page, name, message):
    page.evaluate("""(name) => {
      navigator.mediaDevices.getUserMedia = async () => { throw new DOMException("no", name) };
    }""", name)
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#message")).to_contain_text(message)
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()


def test_no_speech_heard(page):
    """A silent microphone, made with the audio graph because Firefox's fake one always sounds."""
    page.evaluate("""() => {
      navigator.mediaDevices.getUserMedia = async () =>
        new AudioContext().createMediaStreamDestination().stream;
    }""")
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#message")).to_contain_text("cannot hear you", timeout=10000)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_contain_text("No speech was heard")


def test_server_stops_and_comes_back(page, server):
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 4)
    server.stop()
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    kept = page.locator("#writing .word").count()
    assert kept >= 4 and page.locator(".word.newest").count() == 0
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    server.start()
    speak(page, kept + 3)
    page.errors.clear()  # Firefox logs the refused connections


def test_phone_width_in_arabic(page):
    page.set_viewport_size({"width": 375, "height": 720})
    add_handwriting(page, "قلمي")
    show_in(page, "ar")
    assert page.evaluate("document.documentElement.dir") == "rtl"
    page.reload()  # the choice is remembered
    page.get_by_role("button", name="ابدأ الكلام").click()
    wait_for_words(page, 12)
    shoot(page, "phone_arabic_live")
    page.get_by_role("button", name="توقّف").click()
    expect(page.get_by_role("button", name="ابدأ الكلام")).to_be_visible()
    shoot(page, "phone_arabic_stopped")
    add_button(page).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    shoot(page, "phone_arabic_dialog")
    page.set_viewport_size({"width": 320, "height": 600})
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    page.keyboard.press("Escape")
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    assert page.evaluate("sheet.scrollWidth <= sheet.clientWidth")


def test_whole_flow_by_keyboard(page):
    expect(page.get_by_role("button", name="Start speaking")).to_be_focused()
    page.keyboard.press("Space")
    wait_for_words(page, 4)
    page.keyboard.press("Space")  # Enter is a new line while somebody speaks
    expect(page.get_by_role("button", name="Start speaking")).to_be_focused()
    seen = []
    for _ in range(14):
        page.keyboard.press("Tab")
        seen.append(page.evaluate("document.activeElement.id"))
    assert [name for name in ("speech-settings", "copy", "save-picture", "clear", "hand-settings") if name in seen] == \
        ["speech-settings", "copy", "save-picture", "clear", "hand-settings"], seen


def test_without_accounts_nothing_shows_them(page):
    """Neither the menu nor the names in the browser's storage change."""
    expect(page.locator("#open-account")).to_be_hidden()
    assert page.locator("dialog[open], #account-menu:popover-open").count() == 0
    speak(page, 4)
    page.wait_for_timeout(700)
    assert page.evaluate("Object.keys(localStorage).every((key) => !key.includes('@'))")
    page.set_viewport_size({"width": 375, "height": 720})
    page.locator("#open-more").click()
    expect(page.locator("#open-account")).to_be_hidden()


@pytest.mark.parametrize("spoken", ["ar", "en"])
def test_adding_a_handwriting_asks_for_the_language_of_the_page(page, spoken):
    page.locator("#speech-settings").click()
    page.locator(f"#speech-menu label:has([value={spoken}])").click()
    page.keyboard.press("Escape")
    add_button(page).click()
    question = page.get_by_role("group", name="Which language is on your page?")
    expect(question.get_by_role("radio", name="العربية")).to_be_checked()
    for language in ("English", "اردو"):
        expect(question.get_by_role("radio", name=language)).to_be_disabled()
    expect(question.get_by_text("not yet")).to_have_count(2)
    shoot(page, f"add_language_{spoken}")
