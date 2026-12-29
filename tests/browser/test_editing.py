"""Changing the text by hand: cursor, typing, deleting, selecting, pasting, new lines, undo."""
import random

import pytest
from playwright.sync_api import expect

from browser_tools import choose_handwriting
from scripted_server import (MARK_WORDS, SAME_WORDS, field_text, kept_text, paste, selection, shown_lines, word_at,
                             write)
from test_page import add_handwriting, speak

LINE = "واحد اثنان ثلاثة أربعة خمسة"


def centre(page, number):
    box = word_at(page, number).bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def test_type_on_an_empty_page(page):
    write(page, "مرحبا يا صديقي\nسطر ثان")
    assert shown_lines(page) == ["مرحبا يا صديقي", "سطر ثان"]
    expect(page.locator("#hint")).to_be_hidden()
    expect(page.get_by_role("button", name="Copy text")).to_be_enabled()
    assert kept_text(page) == "مرحبا يا صديقي\nسطر ثان"


def test_changed_words_get_ink_and_the_others_keep_theirs(page):
    add_handwriting(page)
    write(page, LINE)
    expect(page.locator("#writing .word img")).to_have_count(5)
    page.evaluate(MARK_WORDS)
    page.evaluate("""() => {
      window.touched = [];
      new MutationObserver((changes) => changes.forEach(({ target, addedNodes }) => {
        if (target.closest(".word")?.number !== undefined) touched.push(target.dataset.text);
        for (const node of addedNodes) if (node.number !== undefined) touched.push(`moved ${node.dataset.text}`);
      })).observe(document.querySelector("#writing"), { subtree: true, childList: true });
    }""")
    word_at(page, 2).click()
    page.keyboard.type("تسعة")
    page.keyboard.press("Enter")
    expect(word_at(page, 2).locator("img")).to_have_attribute("alt", "تسعة")
    assert page.evaluate(SAME_WORDS) == [0, 1, None, 3, 4]
    assert page.evaluate("touched") == []


def test_click_opens_a_word_and_a_second_click_goes_inside(page):
    write(page, LINE)
    word_at(page, 1).click()
    assert selection(page) == (5, 10)
    expect(page.locator(".correcting")).to_have_count(1)
    page.wait_for_timeout(600)  # not a double click
    box = word_at(page, 1).bounding_box()
    page.mouse.click(box["x"] + 1, box["y"] + box["height"] / 2)  # the left edge is the end of the word
    assert selection(page) == (10, 10)
    page.keyboard.type("ي")
    assert field_text(page).split()[1] == "اثناني"
    page.keyboard.press("Enter")  # finishes the word instead of breaking the line
    assert "\n" not in field_text(page)
    expect(page.locator(".correcting")).to_have_count(0)
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["واحد اثناني", "ثلاثة أربعة خمسة"]


def test_escape_takes_a_correction_back(page):
    write(page, LINE)
    word_at(page, 1).click()
    page.keyboard.type("خطأ كبير")
    assert "خطأ كبير" in field_text(page)
    page.keyboard.press("Escape")
    assert field_text(page) == LINE


def test_delete_a_clicked_word(page):
    write(page, LINE)
    word_at(page, 1).click()
    page.keyboard.press("Delete")
    assert field_text(page) == "واحد ثلاثة أربعة خمسة"
    word_at(page, 3).click()
    page.keyboard.press("Backspace")
    assert field_text(page) == "واحد ثلاثة أربعة"


def test_the_right_one_of_two_equal_words_is_deleted(page):
    write(page, "كلمة كلمة كلمة")
    page.evaluate(MARK_WORDS)
    word_at(page, 1).click()
    page.keyboard.press("Delete")
    assert page.evaluate(SAME_WORDS) == [0, 2]


def test_click_between_words_and_type(page):
    write(page, LINE)
    left = word_at(page, 0).bounding_box()["x"]
    y = centre(page, 0)[1]
    page.mouse.click(left - 2, y)
    assert selection(page)[0] in (4, 5) and selection(page)[0] == selection(page)[1]
    page.mouse.click(page.locator("#sheet").bounding_box()["x"] + 10, y)  # behind the last word of the line
    page.keyboard.type(" ستة")
    assert field_text(page) == LINE + " ستة"


def test_drag_over_lines_and_replace(page):
    write(page, "أول ثان ثالث\nرابع خامس سادس\nسابع")
    page.evaluate(MARK_WORDS)
    page.mouse.move(*centre(page, 1))
    page.mouse.down()
    page.mouse.move(*centre(page, 3), steps=4)
    page.mouse.move(*centre(page, 4), steps=4)
    page.mouse.up()
    assert field_text(page)[slice(*selection(page))] == "ثان ثالث\nرابع خامس"
    assert page.locator(".selected").count() == 2
    page.keyboard.type("جديد")
    assert shown_lines(page) == ["أول جديد سادس", "سابع"]
    assert page.evaluate(SAME_WORDS) == [0, None, 5, 6]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["أول ثان ثالث", "رابع خامس سادس", "سابع"]
    assert page.evaluate(SAME_WORDS) == [0, 1, 2, 3, 4, 5, 6]


def test_drag_upwards_and_shift_click(page):
    write(page, LINE)
    page.mouse.move(*centre(page, 3))
    page.mouse.down()
    page.mouse.move(*centre(page, 1), steps=4)
    page.mouse.up()
    assert field_text(page)[slice(*selection(page))] == "اثنان ثلاثة أربعة"
    word_at(page, 0).click()
    page.keyboard.down("Shift")
    word_at(page, 2).click()
    page.keyboard.up("Shift")
    assert field_text(page)[slice(*selection(page))] == "واحد اثنان ثلاثة"


def test_double_and_triple_click(page):
    write(page, "أول ثان\nثالث رابع")
    word_at(page, 2).dblclick()
    assert field_text(page)[slice(*selection(page))] == "ثالث"
    page.wait_for_timeout(600)
    word_at(page, 3).click(click_count=3)
    assert field_text(page)[slice(*selection(page))] == "ثالث رابع"


def test_paste_takes_only_the_text(page):
    write(page, "قبل بعد")
    page.keyboard.press("Home")
    page.keyboard.press("Control+ArrowLeft")
    before = selection(page)[0]
    assert 3 <= before <= 4
    paste(page, "سطر\u200f أول\r\nسطر\u00a0ثان\tهنا ")
    assert " ".join("\n".join(shown_lines(page)).split(" ")).replace("  ", " ") in (
        "قبل سطر أول\nسطر ثان هنا بعد", "قبلسطر أول\nسطر ثان هنا بعد")
    assert "wrong" not in field_text(page)
    page.keyboard.press("Control+z")
    assert field_text(page) == "قبل بعد"


def test_copied_titles_come_back_as_titles(page):
    write(page, "# عنوان\nنص عادي")
    page.keyboard.press("Control+a")
    page.keyboard.press("Control+x")
    assert field_text(page) == ""
    page.keyboard.press("Control+v")
    assert shown_lines(page) == ["# عنوان", "نص عادي"]


def test_enter_splits_and_backspace_joins(page):
    write(page, LINE)
    page.evaluate(MARK_WORDS)
    word_at(page, 2).click()
    page.keyboard.press("Enter")  # the cursor is behind the third word now
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["واحد اثنان ثلاثة", "", "أربعة خمسة"]
    assert page.evaluate(SAME_WORDS) == [0, 1, 2, 3, 4]
    assert kept_text(page) == "واحد اثنان ثلاثة\n\nأربعة خمسة"
    page.reload()
    expect(page.locator("#writing .word")).to_have_count(5)
    assert shown_lines(page) == ["واحد اثنان ثلاثة", "", "أربعة خمسة"]
    word_at(page, 3).click()
    page.keyboard.press("Home")
    page.keyboard.press("Backspace")
    page.keyboard.press("Backspace")
    assert shown_lines(page) == ["واحد اثنان ثلاثةأربعة خمسة"]


def test_undo_and_redo_step_by_step(page):
    write(page, "أول ثان")
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    assert field_text(page) == ""
    page.keyboard.press("Control+z")
    assert field_text(page) == "أول ثان"
    page.keyboard.press("Control+z")
    assert field_text(page) == "أول "  # word by word, not letter by letter
    page.keyboard.press("Control+Shift+z")
    assert field_text(page) == "أول ثان"
    page.get_by_role("button", name="Undo the last change").click()
    page.get_by_role("button", name="Undo the last change").click()
    page.get_by_role("button", name="Undo the last change").click()
    assert field_text(page) == ""
    expect(page.get_by_role("button", name="Undo the last change")).to_be_disabled()
    page.keyboard.press("Control+y")
    assert field_text(page) == "أول"


def test_undo_with_an_arabic_keyboard(page):
    """There Ctrl+Z reports the Arabic letter on the key."""
    write(page, "كلمة")
    page.evaluate("""() => document.querySelector('.typing').dispatchEvent(new KeyboardEvent('keydown',
      { key: 'ئ', code: 'KeyZ', ctrlKey: true, bubbles: true, cancelable: true }))""")
    assert field_text(page) == ""


def cursor_box(page):
    page.wait_for_timeout(60)
    return page.locator(".cursor").bounding_box()


@pytest.mark.parametrize("ink", [False, True])
def test_arrows_move_the_cursor_where_it_should_go(page, ink):
    """Right to left: the left arrow goes on in the text, and the cursor moves to the left on the page."""
    if ink:
        add_handwriting(page)
    write(page, LINE)
    page.keyboard.press("Home")
    if ink:
        expect(page.locator("#writing .word img")).to_have_count(5)
    last = cursor_box(page)["x"]
    assert abs(last - (word_at(page, 0).bounding_box()["x"] + word_at(page, 0).bounding_box()["width"])) < 4
    for offset in range(1, len(LINE) + 1):
        page.keyboard.press("ArrowLeft")
        assert selection(page) == (offset, offset)
        x = cursor_box(page)["x"]
        assert x < last + 0.5, offset
        last = x
    page.keyboard.press("ArrowRight")
    assert selection(page) == (len(LINE) - 1,) * 2


def test_arrows_in_an_english_line(page):
    write(page, "hello world")
    page.keyboard.press("Home")
    first = cursor_box(page)["x"]
    page.keyboard.press("ArrowRight")
    assert selection(page) == (1, 1)
    assert cursor_box(page)["x"] > first
    assert page.locator("#writing .line").first.get_attribute("dir") == "ltr"


def test_english_words_in_an_arabic_line_keep_their_order(page):
    write(page, "قال hello big world ثم ذهب")
    boxes = [word_at(page, i).bounding_box()["x"] for i in range(6)]
    assert boxes[1] < boxes[2] < boxes[3]  # left to right
    assert boxes[0] > boxes[3] and boxes[4] < boxes[1] and boxes[5] < boxes[4]


def test_up_down_home_and_end(page):
    page.set_viewport_size({"width": 500, "height": 800})
    write(page, LINE + " " + LINE + "\n\nقصير")
    page.keyboard.press("Control+Home")
    boxes = []
    for _ in range(4):
        boxes.append(cursor_box(page)["y"])
        page.keyboard.press("ArrowDown")
    pitch = page.evaluate("parseFloat(getComputedStyle(document.getElementById('writing')).lineHeight)")
    assert [round((low - high) / pitch) for high, low in zip(boxes, boxes[1:])] == [1, 1, 1]
    page.keyboard.press("Control+Home")
    page.keyboard.press("End")
    end = selection(page)[0]
    assert 0 < end < len(LINE + " " + LINE)  # the end of the visible line, not of the paragraph
    page.keyboard.press("Shift+Home")
    assert selection(page) == (0, end)
    page.keyboard.press("Shift+ArrowDown")
    assert selection(page)[1] > end


def test_cursor_stays_in_view(page):
    page.set_viewport_size({"width": 700, "height": 500})
    write(page, "\n".join(["سطر"] * 12))
    inside = """() => { const c = document.querySelector('.cursor').getBoundingClientRect(), s = sheet.getBoundingClientRect();
      return c.top >= s.top && c.bottom <= s.bottom }"""
    page.wait_for_timeout(60)
    assert page.evaluate(inside)
    page.keyboard.press("Control+Home")
    page.wait_for_timeout(100)
    assert page.evaluate(inside) and page.evaluate("sheet.scrollTop") < 20


def test_phone_keyboard_that_puts_words_together(page):
    """Android keyboards change a word again and again before they give it."""
    write(page, "أول")
    page.evaluate("""() => {
      const field = document.querySelector('.typing');
      const fire = (type, init) => field.dispatchEvent(new CompositionEvent(type, init));
      const put = (text) => {
        field.setRangeText(text, 4, field.value.length, 'end');
        field.dispatchEvent(new InputEvent('input', { isComposing: true, bubbles: true }));
      };
      field.setRangeText(' ', 3, 3, 'end');
      field.dispatchEvent(new InputEvent('input', { bubbles: true }));
      fire('compositionstart'); put('ك'); put('كل'); put('كلمة'); fire('compositionend');
    }""")
    page.wait_for_timeout(50)
    assert shown_lines(page) == ["أول كلمة"]


def test_finger_taps_and_rests(page):
    write(page, LINE)
    page.evaluate("""([x, y, x2, y2]) => {
      const target = document.elementFromPoint(x, y);
      Element.prototype.setPointerCapture = () => {};
      const fire = (type, x, y) => target.dispatchEvent(new PointerEvent(type,
        { pointerType: 'touch', pointerId: 5, clientX: x, clientY: y, button: 0, bubbles: true }));
      fire('pointerdown', x, y);
      setTimeout(() => { fire('pointermove', x2, y2); fire('pointerup', x2, y2); }, 600);
    }""", [*centre(page, 1), *centre(page, 3)])
    page.wait_for_timeout(800)
    assert field_text(page)[slice(*selection(page))] == "اثنان ثلاثة أربعة"


def test_native_menu_opens_on_the_text_field(page):
    write(page, LINE)
    page.evaluate("""() => document.addEventListener('contextmenu', (event) => {
      window.menuOn = event.target.className; event.preventDefault(); })""")
    word_at(page, 1).click(button="right")
    assert "typing" in page.evaluate("menuOn")
    assert field_text(page)[slice(*selection(page))] == "اثنان"


def test_reload_in_the_middle_of_a_correction(page):
    write(page, LINE)
    word_at(page, 1).click()
    page.keyboard.type("نص")
    page.reload()
    expect(page.locator("#writing .word")).to_have_count(5)
    assert field_text(page) == "واحد نص ثلاثة أربعة خمسة"


def test_changing_the_handwriting_during_a_correction(page):
    add_handwriting(page)
    write(page, LINE)
    word_at(page, 1).click()
    page.keyboard.type("نصف")
    choose_handwriting(page)
    expect(page.locator("#writing img")).to_have_count(0)
    assert field_text(page) == "واحد نصف ثلاثة أربعة خمسة"
    choose_handwriting(page, "My pen")
    expect(page.locator("#writing img")).to_have_count(5)
    choose_handwriting(page)
    page.get_by_role("button", name="Undo the last change").click()
    expect(page.locator("#writing img")).to_have_count(0)  # the old word does not come back in the old ink
    assert field_text(page) == LINE


def test_clear_then_write_then_undo(page):
    write(page, "قديم")
    page.get_by_role("button", name="Clear").click()
    write(page, "جديد")
    page.get_by_role("button", name="Undo", exact=True).click()
    assert shown_lines(page) == ["قديم", "جديد"]
    page.keyboard.press("Tab")
    speak(page, 5)
    assert shown_lines(page)[0] == "قديم"


def test_server_gone_while_editing(page, server):
    add_handwriting(page)
    write(page, LINE)
    server.stop()
    word_at(page, 1).click()
    page.keyboard.type("نص")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    assert shown_lines(page) == ["واحد نص ثلاثة أربعة خمسة"]
    assert kept_text(page) == "واحد نص ثلاثة أربعة خمسة"
    server.start()
    page.errors.clear()


def test_random_changes_give_what_a_plain_text_field_gives(page):
    """Hundreds of changes, compared with the same change of a plain string; then all of them undone."""
    write(page, "بداية")
    chance = random.Random(7)
    pieces = ["ا", "كلمة", " ", "  ", "\n", "x y", "سطر\nآخر", "", "", "كلمة كلمة"]
    expected = "بداية"
    for _ in range(250):
        start = chance.randint(0, len(expected))
        end = min(len(expected), start + chance.choice([0, 0, 1, 3, 9]))
        piece = chance.choice(pieces)
        page.evaluate("""([start, end, piece]) => {
          const field = document.querySelector('.typing');
          field.setRangeText(piece, start, end, 'end');
          field.dispatchEvent(new InputEvent('input', { bubbles: true }));
        }""", [start, end, piece])
        expected = expected[:start] + piece + expected[end:]
        assert field_text(page) == expected
        assert [line.split() for line in shown_lines(page)] == [line.split() for line in expected.split("\n")]
    while page.get_by_role("button", name="Undo the last change").is_enabled():
        page.keyboard.press("Control+z")
    assert field_text(page) == ""
    while page.get_by_role("button", name="Do it again").is_enabled():
        page.keyboard.press("Control+y")
    assert field_text(page) == expected
