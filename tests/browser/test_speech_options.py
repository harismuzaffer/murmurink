"""The menu at the speak button: the language, harakat and corrections."""
import pytest
from playwright.sync_api import expect

from browser_tools import open_more, wait_until_still
from scripted_server import Speaker, kept_text, shown_lines, with_harakat, word_at, write
from test_page import add_handwriting, shoot

BUTTON = "#speech-settings"


def pick(page, name, value):
    page.locator(BUTTON).click()
    page.locator(f"#speech-menu label:has(input[name={name}][value={value}])").click()
    page.keyboard.press("Escape")
    expect(page.locator("#speech-menu")).to_be_hidden()


def test_only_what_is_installed_is_offered(page):
    Speaker(page)
    expect(page.locator(BUTTON)).to_be_hidden()  # nothing to choose
    Speaker(page, harakat=True)
    page.locator(BUTTON).click()
    expect(page.locator("#speech-menu [name=language]")).to_have_count(0)
    expect(page.locator("#speech-menu [name=harakat]")).to_have_count(2)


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
    expect(page.locator("#hint")).to_contain_text("speak English")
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
    assert speaker.starts[-1]["language"] == "ar" and speaker.starts[-1]["harakat"] is False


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
    expect(page.locator("#message")).to_contain_text("Khatt is not running")
    assert shown_lines(page) == ["نص قصير"]
    page.locator(BUTTON).click()
    expect(page.locator("#speech-menu [name=harakat][value=off]")).to_be_checked()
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
    Speaker(page, languages=["ar", "en"], harakat=True)
    page.locator(BUTTON).focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.locator("#speech-menu [name=language][value=ar]")).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("ArrowLeft")
    expect(page.locator("#speech-menu [name=harakat][value=on]")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(BUTTON)).to_be_focused()


@pytest.mark.parametrize("width, height", [(1366, 600), (375, 560)])
@pytest.mark.parametrize("language", ["en", "ar"])
def test_menu_stays_in_the_window(page, width, height, language):
    page.set_viewport_size({"width": width, "height": height})
    Speaker(page, languages=["ar", "en", "ur"], harakat=True)
    if language == "ar":
        open_more(page)
        page.locator("#language").click()
    page.locator(BUTTON).click()
    wait_until_still(page)
    box = page.locator("#speech-menu").bounding_box()
    assert box["x"] >= 0 and box["y"] >= 0 and box["x"] + box["width"] <= width and box["y"] + box["height"] <= height
    shoot(page, f"speech_menu_{language}_{width}")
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
