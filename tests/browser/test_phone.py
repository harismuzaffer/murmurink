"""The page on a phone: nearly all the room is for the text, and everything else is still in reach."""
import pytest
from playwright.sync_api import expect

from browser_tools import show_in, wait_until_still
from scripted_server import Speaker, press, shown_lines, word_at, write
from test_page import shoot

UPRIGHT = [(375, 720, 75), (360, 640, 75), (375, 550, 70), (320, 568, 70)]
SIZES = UPRIGHT + [(720, 360, 70), (640, 360, 70)]
LONG = "ذهبنا إلى البحر في الصباح ثم عدنا إلى البيت وقرأنا كتابا جديدا عن الخط " * 8
BAR = ["#new-line", "#new-paragraph", "#make-title", "#speak", "#speech-settings", "#open-more"]

BOXES = """(all) => all.map((one) => {
  const { left, top, right, bottom } = document.querySelector(one).getBoundingClientRect();
  return [left, top, right, bottom];
})"""


def boxes(page, *selectors):
    return page.evaluate(BOXES, list(selectors))


def overlap(one, other):
    return min(one[2], other[2]) - max(one[0], other[0]) > 0.5 and min(one[3], other[3]) - max(one[1], other[1]) > 0.5


def share(page):
    return page.evaluate("document.getElementById('sheet').offsetHeight / innerHeight * 100")


@pytest.fixture(params=["en", "ar"])
def phone(page, request):
    if request.param == "ar":
        show_in(page, "ar")
    page.set_viewport_size({"width": 375, "height": 720})
    return Speaker(page, fixes=True, harakat=True, languages=["ar", "en"])


def resize(page, width, height):
    page.set_viewport_size({"width": width, "height": height})
    page.wait_for_timeout(100)


def test_room_for_the_text(page, phone):
    for width, height, least in SIZES:
        resize(page, width, height)
        controls = BAR + ["#undo-edit", "#redo-edit"]
        for state in ("idle", "speaking"):
            assert share(page) >= least, (width, height, state)
            assert page.evaluate("[document.documentElement.scrollWidth, document.documentElement.scrollHeight]") == [width, height]
            places = boxes(page, *controls, "#sheet")
            for i, one in enumerate(places):
                assert one[0] >= 0 and one[1] >= 0 and one[2] <= width + 0.5 and one[3] <= height + 0.5
                assert not any(overlap(one, other) for other in places[i + 1:]), (width, height, controls[i])
            for left, top, right, bottom in places[:-1]:
                assert right - left >= 44 and bottom - top >= 44, (width, height)
            assert page.evaluate("""() => [...document.querySelectorAll('footer button, #layout-tools button')].every((one) =>
              one.scrollWidth <= one.clientWidth + 1)"""), (width, height)  # no label is cut
            if state == "idle":
                phone.start()
        phone.stop()



def test_waiting_for_the_microphone_fits_the_button(page, phone):
    page.evaluate("() => { navigator.mediaDevices.getUserMedia = () => new Promise(() => {}) }")  # as while Android asks
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "starting")
    for width, height, _ in SIZES:
        resize(page, width, height)
        assert page.evaluate("(one => one.scrollWidth <= one.clientWidth + 1)(document.getElementById('speak'))"), (width, height)
        assert not overlap(*page.evaluate(BOXES, ["#speak svg", "#speak .short"])), (width, height)



def test_save_and_clear_share_the_whole_row(page, phone):
    """Chromium once pushed them to the right edge and cut the text; Firefox did not."""
    write(page, "hello")
    page.locator("#open-more").click()
    menu, save, clear = boxes(page, "#hand-settings", "#save-picture", "#clear")
    first, last = sorted([save, clear])
    assert first[0] == pytest.approx(menu[0], abs=1) and last[2] == pytest.approx(menu[2], abs=1)
    assert first[2] - first[0] == pytest.approx(last[2] - last[0], abs=1)
    assert page.evaluate("[...document.querySelectorAll('#more button')].every((one) => one.scrollWidth <= one.clientWidth + 1)")


def test_writing_tools_above_the_sheet_and_the_speak_button_below(page, phone):
    for width, height in [(375, 720), (320, 568), (720, 360), (1000, 800), (1366, 640), (1920, 990)]:
        resize(page, width, height)
        sheet, speak, *tools = boxes(page, "#sheet", "#speaking", "#undo-edit", "#redo-edit", "#new-line", "#new-paragraph", "#make-title")
        assert all(tool[3] <= sheet[1] + 0.5 for tool in tools), (width, height)
        assert speak[1] >= sheet[3] or height <= 480  # beside the sheet of a phone on its side


def test_nothing_moves_while_speaking(page, phone):
    controls = BAR + ["#sheet", "#undo-edit"]
    before = boxes(page, *controls)
    phone.start()
    phone.say("السلم عليكم يا محمد")
    assert boxes(page, *controls) == before
    expect(page.locator("#open-more")).to_be_hidden()  # nothing in it can be used now
    expect(page.locator("#copy")).to_be_hidden()
    phone.fix(0, 2, "السلام عليكم")
    page.locator("#offer button").click()
    assert shown_lines(page) == ["السلم عليكم يا محمد"]
    arabic = page.evaluate("document.documentElement.lang") == "ar"
    press(page, "سطر جديد" if arabic else "New line")
    phone.say("جديد")
    assert shown_lines(page) == ["السلم عليكم يا محمد", "جديد"]
    phone.stop()
    assert boxes(page, *controls) == before
    expect(page.locator("#copy")).to_be_visible()


@pytest.mark.parametrize("width, height", [(375, 720), (375, 550), (720, 360)])
def test_messages_do_not_cover_the_newest_line(page, phone, width, height):
    resize(page, width, height)
    phone.start()
    phone.say(LONG)
    phone.fix(0, 1, "وصلنا")
    message, last, sheet = boxes(page, "#offer", "#writing .word:last-of-type", "#sheet")
    assert sheet[3] <= message[1]  # outside the sheet, so over no line at all
    middle = (message[0] + message[2]) / 2
    assert abs(middle - (sheet[0] + sheet[2]) / 2) < 2
    phone.socket.send('{"type": "error", "code": "speech_stuck", "message": "' + "Words may be missing. " * 7 + '"}')
    expect(page.locator("#message")).to_have_class("problem-text")
    page.wait_for_timeout(200)
    message, last = boxes(page, "#notice", "#writing .word:last-of-type")
    assert last[3] - 10 <= message[1]
    page.wait_for_timeout(6500)
    expect(page.locator("#notice")).to_have_css("opacity", "1")  # a problem stays


def test_a_message_that_was_read_goes_away(page, phone):
    phone.start()
    expect(page.locator("#notice")).to_have_css("opacity", "1")
    expect(page.locator("#notice")).to_have_css("opacity", "0", timeout=8000)


def test_the_menu(page, phone):
    phone.start()
    phone.say("ذهبنا إلى البحر")
    phone.stop()
    page.locator("#open-more").click()
    wait_until_still(page)
    for one in ("#hand-settings", "#save-picture", "#clear", "#page-settings", "#open-settings"):
        box = page.locator(one).bounding_box()
        assert box["height"] >= 44 and box["y"] >= 0 and box["y"] + box["height"] <= 720
    page.locator("#page-settings").click()
    expect(page.locator("#page-menu")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#page-menu")).to_be_hidden()
    page.locator("#clear").click()
    expect(page.locator("#more")).to_be_hidden()
    page.locator("#undo").click()
    assert shown_lines(page) == ["ذهبنا إلى البحر"]
    page.locator("#open-more").focus()
    page.keyboard.press("Enter")
    page.keyboard.press("Tab")
    expect(page.locator("#save-picture")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator("#more")).to_be_hidden()
    expect(page.locator("#open-more")).to_be_focused()


@pytest.mark.parametrize("before, after", [((375, 720), (375, 420)), ((375, 550), (375, 270)), ((720, 360), (720, 190))])
def test_editing_with_the_keyboard_open(page, phone, before, after):
    resize(page, *before)
    phone.start()
    phone.say(LONG)
    phone.stop()
    word_at(page, 60).scroll_into_view_if_needed()
    word_at(page, 60).click()
    resize(page, *after)
    page.wait_for_timeout(100)
    page.keyboard.type("كلمة")
    word, sheet, undo, speak = boxes(page, ".cursor", "#sheet", "#undo-edit", "#speak")
    assert word[1] >= sheet[1] and word[3] <= sheet[3]
    assert undo[1] >= 0 and undo[3] <= after[1] and speak[3] <= after[1]
    status = page.locator("#notice")
    message = boxes(page, "#notice")[0]
    assert status.evaluate("(one) => !one.textContent.trim()") or not overlap(word, message)


def test_a_keyboard_that_covers_the_page(page, phone):
    """An iPhone does not make the page smaller for its keyboard. Firefox here cannot do that, so its answer is faked."""
    phone.start()
    phone.say(LONG)
    phone.stop()
    page.locator("#writing .word").last.click()
    cover = """(height) => {
      Object.defineProperty(visualViewport, 'height', { get: () => height, configurable: true });
      visualViewport.dispatchEvent(new Event('resize'));
    }"""
    page.evaluate(cover, 420)
    page.wait_for_timeout(200)
    word, sheet, undo, bar = boxes(page, "#writing .word:last-of-type", "#sheet", "#undo-edit", "footer")
    assert bar[3] <= 420 and undo[1] >= 0
    assert word[1] >= sheet[1] and word[3] <= sheet[3] + 1  # a word's box is higher than its letters
    page.evaluate(cover, 720)
    assert boxes(page, "footer")[0][3] == 720


def test_from_phone_to_desktop_and_back(page, phone):
    """For example a tablet that is turned."""
    write(page, "نص")
    page.locator("#open-more").click()
    resize(page, 1000, 800)
    expect(page.locator("footer > #page-tools #save-picture")).to_be_visible()
    expect(page.locator("header #hand-settings")).to_be_visible()
    expect(page.locator("#page-tools #copy")).to_be_visible()
    expect(page.locator("#open-more")).to_be_hidden()
    resize(page, 375, 720)
    expect(page.locator("#save-picture")).to_be_hidden()
    expect(page.locator("#open-more")).to_be_visible()
    shoot(page, "phone")


IS_EDITING = "document.activeElement.classList.contains('typing')"


def test_no_cursor_until_the_text_is_pressed(page, phone):
    expect(page.locator(".cursor")).to_be_hidden()
    assert not page.evaluate(IS_EDITING)


@pytest.mark.parametrize("width, height, opener", [(375, 720, "#open-more"), (375, 720, "#speech-settings"), (1366, 768, "#page-settings")])
def test_a_menu_does_not_bring_the_keyboard_back(page, phone, width, height, opener):
    resize(page, width, height)
    write(page, "ذهبنا إلى البحر")
    word_at(page, 1).click()
    assert page.evaluate(IS_EDITING)
    page.locator(opener).click()
    assert not page.evaluate(IS_EDITING)
    page.keyboard.press("Escape")
    expect(page.locator(".menu:popover-open")).to_have_count(0)
    assert not page.evaluate(IS_EDITING)


def test_a_press_that_closes_a_menu_does_not_edit(page, phone):
    write(page, "ذهبنا إلى البحر")
    page.locator("#open-more").click()
    page.mouse.click(180, 120)  # on the text, away from the menu
    expect(page.locator(".menu:popover-open")).to_have_count(0)
    assert not page.evaluate(IS_EDITING)
    page.wait_for_timeout(150)  # nobody presses again so soon that both could be one press
    word_at(page, 1).click()  # the next one does
    assert page.evaluate(IS_EDITING)


def test_a_dialog_does_not_bring_the_keyboard_back(page, phone):
    write(page, "ذهبنا إلى البحر")
    word_at(page, 1).click()
    page.evaluate("document.getElementById('add-dialog').showModal()")
    page.evaluate("document.getElementById('add-dialog').close()")
    assert not page.evaluate(IS_EDITING)


def test_the_cursor_goes_with_the_keyboard(page, phone):
    write(page, "ذهبنا إلى البحر")
    word_at(page, 1).click()
    for height in (700, 420):  # the bar of the browser, then the keyboard
        resize(page, 375, height)
        assert page.evaluate(IS_EDITING)
    for height in (500, 600, 700):  # it slides away
        resize(page, 375, height)
    page.wait_for_function(f"!({IS_EDITING})")


def test_turning_the_phone_keeps_the_cursor(page, phone):
    write(page, "ذهبنا إلى البحر")
    resize(page, 720, 360)
    word_at(page, 1).click()
    resize(page, 375, 720)
    page.wait_for_timeout(200)
    assert page.evaluate(IS_EDITING)
