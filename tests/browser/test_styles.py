"""The ready-made handwriting styles, the shape of the page, and another language in the middle of speaking."""
import json

import numpy as np
import pytest
from playwright.sync_api import expect

from browser_tools import choose_handwriting, open_handwritings, show_in
from scripted_server import Speaker, press, shown_lines, word_at, write
from test_page import add_handwriting
from test_page_look import choose, picture_difference
from test_speech_options import pick

LANGUAGES = ["ar", "en", "ur"]
STYLES = [("ar", "Naskh"), ("ar", "Ruqaa"), ("en", "Quick"), ("en", "Joined"), ("en", "Print"), ("ur", "Nastaliq"), ("ur", "Naskh")]
TEXT = {
    "ar": "ذهبت اليوم إلى المكتبة وقرأت كتابا عن تاريخ الخط ثم عدت إلى البيت",
    "en": "This morning I went to the library and read about the history of handwriting",
    "ur": "آج صبح میں لائبریری گئی اور خطاطی کی تاریخ پڑھی وہاں بہت خاموشی تھی",
}
PITCH = "parseFloat(getComputedStyle(document.getElementById('writing')).lineHeight)"
RADIO = "#speech-menu label:has([name=language][value={}])"

# The height of every line of words above the ruled line it belongs to, as whole lines from the first one.
ROWS = """() => {
  const writing = document.getElementById('writing');
  const top = writing.getBoundingClientRect().top;
  const pitch = parseFloat(getComputedStyle(writing).lineHeight);
  return [...writing.querySelectorAll('.line')].map((line) => (line.getBoundingClientRect().top - top - 36) / pitch);
}"""


def loaded_fonts(page):
    return set(page.evaluate("[...document.fonts].filter((one) => one.status === 'loaded').map((one) => one.family.replaceAll('\"', ''))"))


@pytest.mark.parametrize("language, style", STYLES)
def test_a_style_on_the_page(page, language, style):
    speaker = Speaker(page, languages=LANGUAGES)
    if language != "ar":
        pick(page, "language", language)
    choose_handwriting(page, style)
    speaker.start()
    speaker.say(TEXT[language])
    press(page, "New line")
    speaker.say(TEXT[language])
    speaker.stop()
    page.evaluate("document.fonts.ready")
    assert f"Murmurink {style}" in loaded_fonts(page)
    rows = page.evaluate(ROWS)
    assert all(abs(row - round(row)) < 0.02 for row in rows), rows  # each line is exactly as high as the ruling
    # A click between two letters puts the cursor there, on the line of the word.
    box = word_at(page, 2).bounding_box()
    page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.keyboard.press("Escape")
    expect(page.locator(".cursor")).to_be_visible()  # painted with the next frame
    cursor = page.locator(".cursor").bounding_box()
    word = word_at(page, 2).bounding_box()
    assert word["x"] - 3 <= cursor["x"] <= word["x"] + word["width"] + 3
    assert word["y"] - 3 <= cursor["y"] + cursor["height"] / 2 <= word["y"] + word["height"] + 3


@pytest.mark.parametrize("language", ["en", "ur"])
def test_the_saved_picture_has_the_style(page, language):
    Speaker(page, languages=LANGUAGES)
    pick(page, "language", language)
    write(page, "# " + TEXT[language][:12] + "\n" + TEXT[language])
    difference = picture_difference(page)
    assert difference.mean() < 3 and np.percentile(difference, 99) < 30


def test_each_language_remembers_its_style(page):
    Speaker(page, languages=LANGUAGES)
    choose_handwriting(page, "Ruqaa")
    pick(page, "language", "en")
    expect(page.locator("#hand-name")).to_have_text("Quick")
    choose_handwriting(page, "Print")
    page.reload()
    expect(page.locator("#hand-name")).to_have_text("Print")
    pick(page, "language", "ar")
    expect(page.locator("#hand-name")).to_have_text("Ruqaa")


def test_a_learned_handwriting_is_for_arabic(page):
    Speaker(page, languages=LANGUAGES)
    open_handwritings(page)
    expect(page.locator("#manage")).to_be_hidden()  # nothing to rename or delete yet
    page.keyboard.press("Escape")
    add_handwriting(page)
    open_handwritings(page)
    expect(page.locator("#manage")).to_be_visible()
    expect(page.locator("#own-hands .sample img")).to_have_count(3)
    expect(page.locator("#not-learned")).to_be_hidden()
    page.keyboard.press("Escape")
    pick(page, "language", "en")
    open_handwritings(page)
    expect(page.locator("#hand-menu label")).to_have_count(3)
    expect(page.locator("#not-learned")).to_be_visible()
    page.keyboard.press("Escape")
    pick(page, "language", "ar")
    expect(page.locator("#hand-name")).to_have_text("My pen")  # still the choice for Arabic


def test_only_the_fonts_in_use_are_loaded(page):
    asked = []
    page.on("request", lambda request: asked.append(request.url.split("/")[-1]) if "/fonts/" in request.url else None)
    Speaker(page, languages=LANGUAGES)
    write(page, TEXT["ar"])
    page.wait_for_timeout(300)
    assert set(asked) == {"khatt-line.woff2", "amiri.woff2"}


def test_text_never_waits_for_a_font_and_does_not_move_when_it_comes(page):
    held = []
    page.route("**/noto-nastaliq-urdu.woff2", held.append)
    speaker = Speaker(page, languages=LANGUAGES)
    pick(page, "language", "ur")
    speaker.start()
    speaker.say(TEXT["ur"][:30])
    pitch, rows = page.evaluate(PITCH), page.evaluate(ROWS)
    assert "Murmurink Nastaliq" not in loaded_fonts(page)
    assert word_at(page, 0).evaluate("(word) => word.checkVisibility() && word.offsetWidth > 5")
    held[0].continue_()
    page.wait_for_timeout(700)
    assert "Murmurink Nastaliq" in loaded_fonts(page)
    assert (page.evaluate(PITCH), page.evaluate(ROWS)) == (pitch, rows)


def test_a_font_that_cannot_be_loaded(page):
    page.route("**/fonts/*", lambda route: route.abort())
    speaker = Speaker(page, languages=LANGUAGES)
    speaker.start()
    speaker.say(TEXT["ar"])
    speaker.stop()
    assert shown_lines(page) == [TEXT["ar"]]
    with page.expect_download():
        page.get_by_role("button", name="Save picture").click()
    page.errors[:] = [error for error in page.errors if "font" not in error.lower()]


def test_nastaliq_lines_are_higher_before_the_first_word(page):
    speaker = Speaker(page, languages=LANGUAGES)
    usual = page.evaluate(PITCH)
    pick(page, "language", "ur")
    higher = page.evaluate(PITCH)
    assert higher > 1.3 * usual
    speaker.start()
    for word in TEXT["ur"].split():
        speaker.say(word, unsettled=1)
        assert page.evaluate(PITCH) == higher
    speaker.stop()
    pick(page, "language", "ar")
    assert page.evaluate(PITCH) == higher  # the Urdu text is still there
    page.locator("#clear").click()
    assert page.evaluate(PITCH) == usual


@pytest.mark.parametrize("size", [7, 28])
def test_every_style_fits_its_ruling_in_other_sizes(page, size):
    Speaker(page, languages=LANGUAGES)
    choose(page, paper="squared", size=size)
    write(page, "\n".join(["# " + TEXT["en"][:12], TEXT["en"], TEXT["ar"], TEXT["ur"]]))
    page.evaluate("document.fonts.ready")
    rows = page.evaluate(ROWS)
    assert all(abs(row * 2 - round(row * 2)) < 0.05 for row in rows), rows


# --- The shape of the page

@pytest.mark.parametrize("width, height", [(320, 568), (375, 720), (768, 1024), (1024, 768), (1366, 640), (1920, 990), (2560, 1300)])
def test_the_sheet_and_the_button_stand_in_the_middle(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    speaker = Speaker(page, languages=LANGUAGES)
    measure = """() => {
      const middle = (one) => { const box = document.querySelector(one).getBoundingClientRect(); return [(box.left + box.right) / 2, box.top, box.width]; };
      const writing = getComputedStyle(document.getElementById('writing'));
      return { sheet: middle('#sheet')[0], width: middle('#sheet')[2], button: middle('#speaking'), margins: [writing.paddingLeft, writing.paddingRight] };
    }"""
    before = page.evaluate(measure)
    assert abs(before["sheet"] - width / 2) <= 1 and before["margins"][0] == before["margins"][1]
    assert abs(before["button"][0] - width / 2) <= 1
    assert before["width"] == (min(width - 48, 1560) if width > 820 else width - 12)  # as wide as is good to read
    speaker.start()
    assert page.evaluate(measure)["button"] == before["button"]
    speaker.stop()
    for language in ("ur", "en"):
        pick(page, "language", language)
        assert page.evaluate(measure)["button"] == before["button"]
    show_in(page, "ar")
    assert page.evaluate(measure)["button"] == before["button"]


# --- Another language while speaking

class TwoRecordings(Speaker):
    """Keeps what each recording sent, and lets the test decide when the last words of one come."""

    def __init__(self, page, **options):
        self.recordings = []
        super().__init__(page, **options)

    def connect(self, socket):
        recording = {"socket": socket, "audio": [], "start": None, "stopped": False}
        self.recordings.append(recording)
        self.socket = socket
        socket.on_message(lambda message: self.note(recording, message))

    def note(self, recording, message):
        if isinstance(message, bytes):
            recording["audio"].append(message)
        elif json.loads(message)["type"] == "start":
            recording["start"] = json.loads(message)
            self.words = []
            self.starts.append(recording["start"])
        else:
            recording["stopped"] = True

    def wait(self, is_so):
        for _ in range(250):
            if is_so():
                return
            self.page.wait_for_timeout(20)
        raise AssertionError("it did not happen")


def change_while_speaking(page, language):
    page.locator("#speech-settings").click()
    page.locator(RADIO.format(language)).click()
    expect(page.locator("#speech-menu")).to_be_hidden()  # the page is free again


def test_another_language_while_speaking_loses_nothing(page):
    speaker = TwoRecordings(page, languages=LANGUAGES)
    speaker.start()
    speaker.say("ذهبت اليوم إلى", unsettled=1)
    change_while_speaking(page, "en")
    first = speaker.recordings[0]
    speaker.wait(lambda: first["stopped"])
    page.wait_for_timeout(600)  # the last words take a while, and the speaker goes on
    assert len(speaker.recordings) == 1
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    speaker.words[-1]["text"] = "المكتبة"  # what the end of the old recording was really about
    speaker.settle()
    speaker.send(final=True)
    speaker.wait(lambda: len(speaker.recordings) == 2 and len(speaker.recordings[1]["audio"]) > 50)
    second = speaker.recordings[1]
    assert (first["start"]["language"], second["start"]["language"]) == ("ar", "en")
    speaker.say("then home again")
    page.locator("#speak").click()
    speaker.wait(lambda: second["stopped"])
    speaker.send(final=True)
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    expect(page.locator("#message")).to_contain_text("Click a word")
    assert shown_lines(page) == ["ذهبت اليوم المكتبة", "then home again"]
    # The microphone plays an even tone. Lost or doubled sound would be a jump in it.
    sound = np.frombuffer(b"".join(first["audio"] + second["audio"]), np.int16).astype(float)
    seam = sum(map(len, first["audio"])) // 2
    turn = 2 * np.cos(2 * np.pi * 440 / 16000)
    jumps = np.abs(sound[2:] + sound[:-2] - turn * sound[1:-1])
    loud = np.abs(sound).max()
    assert loud > 500
    assert jumps[seam - 20:seam + 20].max() < 0.02 * loud, "sound is missing where the language changed"


def test_two_quick_changes_make_one_new_recording(page):
    speaker = TwoRecordings(page, languages=LANGUAGES)
    speaker.start()
    speaker.say("ذهبت")
    change_while_speaking(page, "ur")
    change_while_speaking(page, "en")
    speaker.wait(lambda: speaker.recordings[0]["stopped"])
    page.locator("#speak").click()  # and stops before the new recording has begun
    speaker.send(final=True)
    speaker.wait(lambda: len(speaker.recordings) == 2 and speaker.recordings[1]["stopped"])
    assert speaker.recordings[1]["start"]["language"] == "en" and speaker.recordings[1]["audio"]
    speaker.say("hello")
    speaker.send(final=True)
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    assert shown_lines(page) == ["ذهبت", "hello"]


def test_a_problem_during_the_change_is_shown(page):
    speaker = TwoRecordings(page, languages=LANGUAGES)
    speaker.start()
    speaker.say("ذهبت")
    change_while_speaking(page, "en")
    speaker.recordings[0]["socket"].send(json.dumps({"type": "error", "code": "speech_stuck", "message": "stuck"}))
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    expect(page.locator("#message")).to_have_class("problem-text")
    assert shown_lines(page) == ["ذهبت"]


def test_the_reason_of_a_stop_appears_at_once_and_stays(page):
    """Somebody who goes on speaking must see that nobody listens. It is written once, or a screen reader says it twice."""
    speaker = TwoRecordings(page, languages=LANGUAGES)
    speaker.start()
    speaker.say("ذهبت")
    page.evaluate("""() => {
      window.told = [];
      const place = document.getElementById('message');
      new MutationObserver(() => told.push(place.textContent)).observe(place, { childList: true, characterData: true, subtree: true });
    }""")
    socket = speaker.recordings[0]["socket"]
    socket.send(json.dumps({"type": "please_stop", "code": "too_slow", "message": "This computer is too slow."}))
    expect(page.locator("#message")).to_have_text("This computer is too slow.")
    expect(page.locator("#speak")).to_have_attribute("data-state", "finishing")  # the last words are not there yet
    speaker.wait(lambda: speaker.recordings[0]["stopped"])
    socket.send(json.dumps({"type": "working"}))
    speaker.say("اليوم")
    speaker.send(final=True)
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    page.wait_for_timeout(200)
    assert page.evaluate("told") == ["This computer is too slow."]
    assert shown_lines(page) == ["ذهبت اليوم"]


@pytest.mark.parametrize("version, styles", [(133, ["Naskh"]), (134, ["Nastaliq", "Naskh"])])
def test_no_nastaliq_where_the_browser_hangs_on_it(firefox, server, version, styles):
    """Also not if it was chosen before, with another version."""
    context = firefox.new_context(locale="en-US", user_agent=f"Mozilla/5.0 (Linux; Android 15) Chrome/{version}.0.0.0 Mobile")
    page = context.new_page()
    page.add_init_script("""localStorage.setItem('khatt-styles', '{"ur": "nastaliq"}')""")
    page.goto(server.address)
    Speaker(page, languages=LANGUAGES)
    pick(page, "language", "ur")
    open_handwritings(page)
    assert page.locator("#ready-styles bdi").all_inner_texts() == styles
    expect(page.locator("#hand-name")).to_have_text(styles[0])
    assert page.locator("#sheet").get_attribute("data-ur") == styles[0].lower()
    context.close()
