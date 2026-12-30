"""Learned handwritings for English and Urdu beside the one for Arabic: adding it, choosing it and writing with it."""
import pytest
from playwright.sync_api import expect

from browser_tools import OWN, add_button, choose_handwriting, chosen_handwriting, open_handwritings, open_more, show_in
from scripted_server import Speaker, press, write
from test_page import WRITERS, add_handwriting
from test_speech_options import pick

LANGUAGES = ["ar", "en", "ur"]
QUESTION = "#hand-language label:has([value={}])"


@pytest.fixture
def speaker(page):
    return Speaker(page, languages=LANGUAGES, hands=LANGUAGES)


def add_english(page, name="My English"):
    """Learn a handwriting while English is spoken."""
    add_button(page).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#sample .word img").first).to_be_visible(timeout=20000)
    page.get_by_label("Name").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#hand-name")).to_have_text(name)


def test_the_question_shows_help_and_text_for_the_language(page, speaker):
    add_button(page).click()
    expect(page.locator(QUESTION.format("ar") + " input")).to_be_checked()  # Arabic is spoken
    expect(page.locator("#photo-help")).to_contain_text("written in Arabic")
    page.locator(QUESTION.format("en")).click()
    expect(page.locator("#photo-help")).to_contain_text("written in English")
    expect(page.locator("#passage")).to_have_attribute("dir", "ltr")
    assert page.locator("#passage").text_content().startswith("Dear Grandma")
    page.locator("#pages-step summary").click()
    expect(page.locator("#write-help")).to_contain_text("every capital")
    page.locator(QUESTION.format("ur")).click()
    expect(page.locator("#photo-help")).to_contain_text("written in Urdu")
    expect(page.locator("#write-help")).to_contain_text("every Urdu letter")
    expect(page.locator("#passage")).to_have_attribute("dir", "rtl")
    expect(page.locator("#passage")).to_have_attribute("lang", "ur")


def test_a_language_without_a_reader_cannot_be_chosen(page):
    Speaker(page, languages=LANGUAGES, hands=["ar", "en"])
    add_button(page).click()
    expect(page.locator(QUESTION.format("ur") + " input")).to_be_disabled()
    expect(page.locator(QUESTION.format("ur"))).to_contain_text("not yet")


@pytest.mark.parametrize("language, name", [("ar", "Arabic"), ("en", "English"), ("ur", "Urdu")])
def test_a_page_in_another_language_is_refused_by_name(page, speaker, language, name):
    failed = {"id": "a" * 12, "state": "failed", "progress": 1, "error": {"code": "unreadable_page", "message": f"Not {name}", "page": 1}}
    page.route("**/api/learn", lambda route: route.fulfill(json=failed, status=202))
    show_in(page, "ar")
    open_more(page)
    page.locator("#hand-settings").click()
    page.locator("#add").click()
    page.locator(QUESTION.format(language)).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    page.locator("#learn").click()
    named = {"ar": "بالعربية", "en": "بالإنجليزية", "ur": "بالأردية"}[language]
    expect(page.locator("#add-dialog .problem")).to_contain_text(f"اختر صفحة مكتوبة {named}")


def test_urdu_lines_are_drawn_in_the_urdu_handwriting(page, speaker):
    add_handwriting(page)
    arabic = chosen_handwriting(page)
    pick(page, "language", "ur")
    add_english(page, "My Urdu")  # in the language that is spoken
    urdu = chosen_handwriting(page)
    expect(page.locator("#message")).to_contain_text("It is used when you write Urdu")
    write(page, "یہ گھر بڑا ہے")
    images = page.locator("#writing .word img")
    expect(images).to_have_count(4)
    drawn_in = lambda: set(images.evaluate_all("(all) => all.map((one) => one.src.split('/')[5])"))  # noqa: E731
    assert drawn_in() == {urdu}
    press(page, "New line")
    write(page, "نص عربي")
    expect(images).to_have_count(6)
    assert drawn_in() == {urdu, arabic}


def test_a_line_that_becomes_urdu_changes_its_handwriting(page, speaker):
    pick(page, "language", "ur")
    add_english(page, "My Urdu")
    images = page.locator("#writing .word img")
    write(page, "سلام ")  # it could be Arabic, which has no handwriting here
    expect(page.locator("#writing .word")).to_have_count(1)
    expect(images).to_have_count(0)
    page.keyboard.type("ہے بڑا ")
    expect(images).to_have_count(3)


def test_the_chosen_language_and_its_text_are_sent(page, speaker):
    add_button(page).click()
    page.locator(QUESTION.format("en")).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    page.locator("#choice-0").select_option("suggested")
    with page.expect_request("**/api/learn") as sent:
        page.get_by_role("button", name="Learn my handwriting").click()
    body = sent.value.post_data_buffer.decode("utf-8", "ignore")
    assert 'name="language"\r\n\r\nen\r\n' in body and "Dear Grandma" in body


def test_each_language_has_and_remembers_its_own_hand(page, speaker):
    add_handwriting(page)
    arabic = chosen_handwriting(page)
    pick(page, "language", "en")
    expect(page.locator("#hand-name")).to_have_text("Quick")
    add_english(page)
    expect(page.locator("#message")).to_contain_text("It is used when you write English")
    expect(page.locator("#hand-name")).to_have_text("My English")
    english = chosen_handwriting(page)
    assert english != arabic
    expect(page.locator(OWN)).to_have_count(1)  # the Arabic one is not offered for English
    page.reload()
    expect(page.locator("#hand-name")).to_have_text("My English")
    pick(page, "language", "ar")
    expect(page.locator("#hand-name")).to_have_text("My pen")
    assert chosen_handwriting(page) == arabic
    # A ready-made style for Arabic leaves the choice for English alone.
    choose_handwriting(page)
    pick(page, "language", "en")
    expect(page.locator("#hand-name")).to_have_text("My English")


def test_a_dictation_asks_for_the_hands_of_all_languages(page, speaker):
    speaker.start()
    speaker.stop()
    assert "handwritings" not in speaker.starts[-1]  # as before
    add_handwriting(page)
    arabic = chosen_handwriting(page)
    pick(page, "language", "en")
    add_english(page)
    english = chosen_handwriting(page)
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["handwriting"] == arabic
    assert speaker.starts[-1]["handwritings"] == {"ar": arabic, "en": english}


def test_typed_words_are_drawn_from_left_to_right(page, speaker):
    pick(page, "language", "en")
    add_english(page)
    write(page, "Some words by hand")
    images = page.locator("#writing .word img")
    expect(images).to_have_count(4)
    assert images.evaluate_all("(all) => all.map((one) => one.alt)") == ["Some", "words", "by", "hand"]
    places = images.evaluate_all("(all) => all.map((one) => one.getBoundingClientRect().left)")
    assert places == sorted(places)
    # Arabic words have no ink in it, and stay readable.
    press(page, "New line")
    write(page, "نص عربي")
    expect(page.locator("#writing .word")).to_have_count(6)
    expect(images).to_have_count(4)


def test_english_ink_in_an_arabic_line_keeps_its_order(page, speaker):
    pick(page, "language", "en")
    add_english(page)
    write(page, "قال Hello world again ثم ذهب")
    expect(page.locator("#writing .word img")).to_have_count(3)
    places = page.locator("#writing .word").evaluate_all("(all) => all.map((one) => one.getBoundingClientRect().left)")
    assert places[1] < places[2] < places[3]  # the English words from left to right
    assert places[0] > places[3] and places[1] > places[4] > places[5]  # within a line that runs to the left


def test_deleting_one_changes_only_its_language(page, speaker):
    add_handwriting(page)
    pick(page, "language", "en")
    add_english(page)
    open_handwritings(page)
    page.locator("#manage").click()
    row = page.locator("#saved li", has_text="My English")
    expect(row).to_contain_text("English ·")
    row.get_by_role("button", name="Delete").click()
    row.get_by_role("button", name="Delete").click()
    page.locator("#manage-dialog .close").click()
    expect(page.locator("#hand-name")).to_have_text("Quick")
    pick(page, "language", "ar")
    expect(page.locator("#hand-name")).to_have_text("My pen")


def test_help_in_arabic(page, speaker):
    show_in(page, "ar")
    open_more(page)
    page.locator("#hand-settings").click()
    page.locator("#add").click()
    page.locator(QUESTION.format("en")).click()
    expect(page.locator("#photo-help")).to_contain_text("بالإنجليزية")
