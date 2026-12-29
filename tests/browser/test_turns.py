"""Speech that goes over to another language: a new line where the writing direction changes, and the language shown."""
import pytest
from playwright.sync_api import expect

from scripted_server import Speaker, field_text, kept_text, press, shown_lines, word_at, write
from test_speech_options import pick

SPOKEN = "#spoken"


@pytest.fixture
def speaker(page):
    return Speaker(page, languages=["ar", "en", "ur"], fixes=True, notice=True)


def direction(page, line):
    return page.locator("#writing .line").nth(line).get_attribute("dir")


def test_english_after_arabic_starts_a_line(page, speaker):
    speaker.start()
    assert speaker.starts[-1]["notice"] is True
    speaker.say("ذهبنا إلى البيت", language="ar")
    speaker.say("good morning", unsettled=2, language="en")
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning"]
    assert [direction(page, 0), direction(page, 1)] == ["rtl", "ltr"]
    sheet, word = page.locator("#sheet").bounding_box(), word_at(page, 3).bounding_box()
    assert word["x"] < sheet["x"] + sheet["width"] / 3, "English starts at the left"
    speaker.settle()
    speaker.say("ثم عدنا", language="ar")
    speaker.stop()
    text = "ذهبنا إلى البيت\ngood morning\nثم عدنا"
    assert "\n".join(shown_lines(page)) == field_text(page) == kept_text(page) == text


def test_the_same_direction_stays_in_the_line(page, speaker):
    speaker.start()
    speaker.say("ذهبنا إلى", language="ar")
    speaker.say("glow کی دیوانی", unsettled=1, language="ur")  # an Urdu word may have Latin letters
    speaker.say("نعم", language="ar")
    speaker.stop()
    assert shown_lines(page) == ["ذهبنا إلى glow کی دیوانی نعم"]


def test_a_guess_that_is_taken_back_leaves_no_line_and_no_step(page, speaker):
    """The first words of a phrase are in the wrong language for a moment, also there and back."""
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    speaker.say("dumb man", unsettled=2, language="en")
    assert len(shown_lines(page)) == 2
    speaker.correct("ثم عدنا", unsettled=2, language="ar")
    assert shown_lines(page) == ["ذهبنا إلى البيت ثم عدنا"]
    expect(page.locator("#undo-edit")).to_be_disabled()
    speaker.stop()
    assert shown_lines(page) == ["ذهبنا إلى البيت ثم عدنا"]


def test_a_guess_in_the_wrong_language_becomes_a_line(page, speaker):
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    speaker.say("قود مورنن", unsettled=2, language="ar")
    speaker.correct("good morning everyone", unsettled=3, language="en")
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning everyone"]
    speaker.stop()


@pytest.mark.parametrize("unsettled", [2, 0])
def test_one_undo_takes_the_line_back(page, speaker, unsettled):
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    speaker.say("good morning", unsettled=unsettled, language="en")
    page.locator("#undo-edit").click()
    assert shown_lines(page) == ["ذهبنا إلى البيت good morning"]
    speaker.say("everyone here", unsettled=1, language="en")
    assert shown_lines(page) == ["ذهبنا إلى البيت good morning everyone here"], "it does not come back by itself"
    page.locator("#redo-edit").click()
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning everyone here"]
    page.locator("#undo-edit").click()
    speaker.stop()
    assert shown_lines(page) == ["ذهبنا إلى البيت good morning everyone here"]
    page.locator("#redo-edit").click()
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning everyone here"]


def test_a_line_that_the_user_has_started_is_enough(page, speaker):
    speaker.start()
    speaker.say("ذهبنا إلى البيت", unsettled=1, language="ar")
    press(page, "New line")
    speaker.say("good morning", unsettled=2, language="en")
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning"]
    speaker.stop()
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning"]


def test_typing_goes_on_at_its_place(page, speaker):
    """The line comes while the user corrects a word; what is typed stays one step for undo."""
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    word_at(page, 1).click()
    page.keyboard.type("في")
    speaker.say("good morning", language="en")
    page.keyboard.type("ها")
    assert shown_lines(page) == ["ذهبنا فيها البيت", "good morning"]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning"]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["ذهبنا إلى البيت good morning"]
    speaker.stop()


def test_a_correction_keeps_the_direction(page, speaker):
    speaker.start()
    speaker.say("good mourning", language="en")
    speaker.fix(1, 2, "morning")
    speaker.say("everyone", language="en")
    speaker.say("نعم", language="ar")
    assert shown_lines(page) == ["good morning everyone", "نعم"]
    speaker.stop()


def test_the_user_changes_the_language_while_speaking(page, speaker):
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    pick(page, "language", "en")
    while len(speaker.starts) < 2:
        page.wait_for_timeout(20)
    assert speaker.starts[-1]["language"] == "en"
    speaker.say("good morning", unsettled=1, language="en")
    assert shown_lines(page) == ["ذهبنا إلى البيت", "good morning"]
    page.locator("#undo-edit").click()
    assert shown_lines(page) == ["ذهبنا إلى البيت good morning"]
    speaker.stop()


def test_without_noticing_the_chosen_language_counts(page):
    """An older server does not name languages."""
    speaker = Speaker(page, languages=["ar", "en"])
    write(page, "ذهبنا إلى البيت")
    pick(page, "language", "en")
    speaker.start()
    assert "notice" not in speaker.starts[-1]
    speaker.say("15 people", unsettled=1)
    speaker.stop()
    assert shown_lines(page) == ["ذهبنا إلى البيت", "15 people"]


# --- The language at the speak button

@pytest.mark.parametrize("width, height", [(1366, 768), (375, 720)])
def test_the_button_shows_the_language_in_use(page, speaker, width, height):
    """And nothing on the page moves for it."""
    page.set_viewport_size({"width": width, "height": height})
    places = """() => ['speak', 'speech-settings', 'sheet', 'message'].map((id) => {
      const { left, top, width, height } = document.getElementById(id).getBoundingClientRect();
      return id === 'message' ? [top] : [left, top, width, height];
    })"""
    speaker.start()
    speaker.say("ذهبنا إلى البيت", language="ar")
    before = page.evaluate(places)
    for language, name in (("en", "English"), ("ur", "اردو"), ("ar", "العربية"), ("en", "English")):
        speaker.say("word" if language == "en" else "نعم", language=language)
        expect(page.locator(SPOKEN)).to_have_text(name)
        assert page.evaluate(places) == before
    page.locator("#speech-settings").click()
    expect(page.locator("#speech-menu [name=language][value=en]")).to_be_checked()
    page.keyboard.press("Escape")
    speaker.stop()
    expect(page.locator(SPOKEN)).to_have_text("العربية")  # the user's choice is where the next recording starts
    speaker.start()
    assert speaker.starts[-1]["language"] == "ar"
    speaker.stop()


def test_an_open_menu_follows_without_changing_its_order(page, speaker):
    speaker.start()
    speaker.say("نعم", language="ar")
    page.locator("#speech-settings").click()
    values = "() => [...document.querySelectorAll('#speech-menu [name=language]')].map((one) => one.value)"
    before = page.evaluate(values)
    speaker.say("good morning", language="en")
    expect(page.locator("#speech-menu [name=language][value=en]")).to_be_checked()
    assert page.evaluate(values) == before
    page.locator("#speech-menu label:has([value=ar])").click()  # back by hand to the chosen language
    while len(speaker.starts) < 2:
        page.wait_for_timeout(20)
    assert speaker.starts[-1]["language"] == "ar"
    expect(page.locator(SPOKEN)).to_have_text("العربية")
    speaker.stop()


def test_following_can_be_switched_off(page, speaker):
    page.evaluate("""localStorage.setItem('khatt-speech', '{"language":"ar","notice":"off"}')""")
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["notice"] is False
