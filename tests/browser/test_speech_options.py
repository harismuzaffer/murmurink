"""The menu at the speak button with the spoken language, and the settings: harakat, corrections, language of the buttons."""
import re

import pytest
from playwright.sync_api import expect

from browser_tools import close_menus, open_settings, show_in, wait_until_still
from scripted_server import Speaker, kept_text, shown_lines, with_harakat, word_at, write
from test_page import add_handwriting, shoot

BUTTON = "#speech-settings"


def pick(page, name, value):
    """The language in the menu at the speak button, harakat and corrections in the settings."""
    if name == "language":
        page.locator(BUTTON).click()
    else:
        open_settings(page)
    page.locator(f"label:has(input[name={name}][value={value}])").click()
    close_menus(page)
    expect(page.locator(".menu:popover-open")).to_have_count(0)


def test_only_what_is_installed_is_offered(page):
    Speaker(page)
    expect(page.locator(BUTTON)).to_be_hidden()  # nothing to choose
    Speaker(page, harakat=True)
    expect(page.locator(BUTTON)).to_be_hidden()
    open_settings(page)
    expect(page.locator("#settings-menu [name=harakat]")).to_have_count(2)
    expect(page.locator("#settings-menu :is([name=fixes], #own-words)")).to_have_count(0)


def test_each_language_is_named_for_what_it_is(page):
    """The language that is spoken and the one of the buttons cannot be taken for each other."""
    Speaker(page, languages=["ar", "en", "ur"], harakat=True, fixes=True)
    expect(page.locator(BUTTON)).to_have_text(re.compile(r"I speak\s+العربية"))
    page.locator(BUTTON).click()
    menu = page.locator("#speech-menu")
    expect(menu.locator("legend")).to_have_text(["Language you speak"])
    expect(menu.locator("label")).to_have_text(["العربية", "English", "اردو"])
    page.keyboard.press("Escape")
    open_settings(page)
    expect(page.get_by_role("group", name="App language")).to_be_visible()
    page.keyboard.press("Escape")
    show_in(page, "ar")
    assert page.evaluate("document.documentElement.dir") == "rtl"
    expect(page.locator(BUTTON)).to_have_text(re.compile(r"أتكلم\s+العربية"))  # the spoken language is the same
    show_in(page, "en")
    assert page.evaluate("document.documentElement.dir") == "ltr"


def test_an_empty_page_says_once_what_to_do(page):
    Speaker(page, languages=["ar", "en", "ur"])
    for language, text in {"en": "Speak or type here.", "ur": "بولیں یا یہاں لکھیں۔", "ar": "تكلّم أو اكتب هنا."}.items():
        pick(page, "language", language)
        expect(page.locator("#sheet")).to_have_text(text)
        expect(page.locator("#message")).to_be_empty()


def test_start_message_and_memory(page):
    speaker = Speaker(page, languages=["ar", "en", "ur"], harakat=True)
    speaker.start()
    speaker.stop()
    usual = {"type": "start", "handwriting": None, "language": "ar", "harakat": False}
    assert speaker.starts[-1] == usual
    pick(page, "harakat", "on")
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1] == usual | {"harakat": True}
    pick(page, "language", "en")
    expect(page.locator("#hint")).to_have_text("Speak or type here.")
    speaker.start()
    speaker.say("Hello big world")
    speaker.stop()
    assert speaker.starts[-1] == usual | {"language": "en"}
    assert page.locator("#writing .line").get_attribute("dir") == "ltr"
    first, last = word_at(page, 0).bounding_box(), word_at(page, 2).bounding_box()
    sheet = page.locator("#sheet").bounding_box()
    assert first["x"] < sheet["x"] + 100 and first["x"] < last["x"]


def test_a_language_that_is_gone_becomes_arabic(page):
    page.evaluate("""localStorage.setItem('khatt-speech', '{"language":"ur","harakat":"maybe"}')""")
    speaker = Speaker(page, harakat=True)
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["language"] == "ar" and speaker.starts[-1]["harakat"] is True


def test_usual_switches(page):
    """Harakat are on, and nobody is followed into another language."""
    speaker = Speaker(page, languages=["ar", "en", "ur"], harakat=True, notice=True, is_new=True)
    speaker.start()
    speaker.stop()
    assert (speaker.starts[-1]["harakat"], speaker.starts[-1]["notice"]) == (True, False)
    # What an older version stored together with the language says nothing about these two; the language stays.
    page.evaluate("""localStorage.setItem('khatt-speech', '{"language":"ur","harakat":"off","fixes":"on","notice":"on"}')""")
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    pick(page, "language", "ar")
    open_settings(page)
    expect(page.locator("[name=harakat][value=on]")).to_be_checked()
    expect(page.locator("[name=notice][value=off]")).to_be_checked()
    close_menus(page)
    # From now on the choice of the user counts.
    pick(page, "harakat", "off")
    pick(page, "notice", "on")
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    speaker.start()
    speaker.stop()
    assert (speaker.starts[-1]["harakat"], speaker.starts[-1]["notice"]) == (False, True)


def test_harakat_are_offered_only_where_arabic_may_be_spoken(page):
    speaker = Speaker(page, languages=["ar", "en", "ur"], harakat=True, notice=True, is_new=True)
    switch = page.locator("#settings-menu [name=harakat]")
    for language, count in (("en", 0), ("ur", 0), ("ar", 2), ("en", 0)):
        pick(page, "language", language)
        expect(switch).to_have_count(count)
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["harakat"] is False
    pick(page, "notice", "on")  # the speaker may go over to Arabic
    expect(switch).to_have_count(2)
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["harakat"] is True


def test_harakat_for_text_on_the_page(page):
    add_handwriting(page)
    speaker = Speaker(page, harakat=True)
    write(page, "# عنوان\nنص قصير hello")
    page.locator("#speak").focus()
    pick(page, "harakat", "on")
    expect(page.locator("#message")).to_have_text("Harakat added.")
    assert speaker.asked == [["عنوان", "نص", "قصير", "hello"]]
    marked = f"# {with_harakat('عنوان')}\n{with_harakat('نص')} {with_harakat('قصير')} hello"
    assert "\n".join(shown_lines(page)) == marked
    expect(page.locator("#writing .word img").first).to_have_attribute("alt", with_harakat("عنوان"))
    assert kept_text(page) == marked
    pick(page, "harakat", "off")
    expect(page.locator("#message")).to_have_text("Harakat removed.")
    assert "\n".join(shown_lines(page)) == "# عنوان\nنص قصير hello"
    expect(page.locator("#writing .word img").first).to_have_attribute("alt", "عنوان")


def test_own_marks_stay_when_harakat_are_switched_off(page):
    Speaker(page, harakat=True)
    write(page, "نصّ")
    pick(page, "harakat", "on")
    expect(page.locator("#message")).to_have_text("Harakat added.")
    pick(page, "harakat", "off")
    assert shown_lines(page) == ["نصّ"]


def test_harakat_that_fail_change_nothing(page):
    Speaker(page, harakat=True)
    write(page, "نص قصير")
    page.route("**/api/harakat", lambda route: route.abort())
    pick(page, "harakat", "on")
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    assert shown_lines(page) == ["نص قصير"]
    open_settings(page)
    expect(page.locator("[name=harakat][value=off]")).to_be_checked()
    page.errors.clear()


def test_a_word_changed_while_harakat_are_on_their_way(page):
    Speaker(page, harakat=True)
    write(page, "نص قصير")
    held = []
    page.route("**/api/harakat", held.append)
    pick(page, "harakat", "on")
    word_at(page, 0).click()
    page.keyboard.type("بيدي")
    held[0].fulfill(json={"words": [with_harakat("نص"), with_harakat("قصير")]})
    expect(page.locator("#message")).to_have_text("Harakat added.")
    assert shown_lines(page) == [f"بيدي {with_harakat('قصير')}"]


def test_menu_by_keyboard(page):
    Speaker(page, languages=["ar", "en"], harakat=True, notice=True)
    page.locator(BUTTON).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.locator("[name=language][value=ar]")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.locator("[name=language][value=en]")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(BUTTON)).to_be_focused()
    page.locator("#open-settings").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    page.keyboard.press("ArrowLeft")
    expect(page.locator("[name=harakat][value=on]")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#open-settings")).to_be_focused()


@pytest.mark.parametrize("width, height", [(1366, 600), (375, 560)])
@pytest.mark.parametrize("language", ["en", "ar"])
def test_menus_stay_in_the_window(page, width, height, language):
    page.set_viewport_size({"width": width, "height": height})
    Speaker(page, languages=["ar", "en", "ur"], harakat=True, fixes=True)
    if language == "ar":
        show_in(page, "ar")
    for menu, show in {"speech": lambda: page.locator(BUTTON).click(), "settings": lambda: open_settings(page)}.items():
        show()
        wait_until_still(page)
        box = page.locator(f"#{menu}-menu").bounding_box()
        assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height
        shoot(page, f"{menu}_menu_{language}_{width}")
        close_menus(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= width


def test_urdu_lines_are_not_mixed_with_ink(page):
    """Some Urdu words have only letters that the handwriting knows; the line is in the normal font all the same."""
    speaker = Speaker(page, languages=["ar", "ur"], harakat=True)
    add_handwriting(page)
    write(page, "یہ زمین محسوس نہیں کرتی ہے\nذهبنا في الصباح")
    urdu, arabic = page.locator("#writing .line").nth(0), page.locator("#writing .line").nth(1)
    expect(arabic.locator("img")).to_have_count(3)
    expect(urdu.locator("img")).to_have_count(0)
    pick(page, "harakat", "on")
    expect(page.locator("#message")).to_contain_text("added")
    assert speaker.asked == [["ذهبنا", "في", "الصباح"]]
    assert shown_lines(page)[0] == "یہ زمین محسوس نہیں کرتی ہے"
    expect(urdu.locator("img")).to_have_count(0)
