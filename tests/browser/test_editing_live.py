"""Changing the text while more words arrive. Nothing the user does may be undone by a message, and no word lost."""
import random

import pytest
from playwright.sync_api import expect

from browser_tools import wait_for_words
from scripted_server import (Speaker, field_text, kept_text, paste, selection, shown_lines, with_harakat, word_at,
                             write)
from test_page import add_handwriting


@pytest.fixture
def speaker(page):
    return Speaker(page)


def test_correcting_while_words_arrive(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة أربعة", unsettled=2)
    assert field_text(page) == "واحد اثنان"  # the others are locked
    word_at(page, 0).click()
    page.keyboard.type("أح")
    speaker.say("خمسة ستة", unsettled=2)
    assert selection(page) == (2, 2)
    page.keyboard.type("د")
    speaker.say("سبعة", unsettled=1)
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["أحد اثنان ثلاثة أربعة خمسة ستة سبعة"]
    speaker.stop()
    assert shown_lines(page) == ["أحد اثنان ثلاثة أربعة خمسة ستة سبعة"]
    assert kept_text(page) == "أحد اثنان ثلاثة أربعة خمسة ستة سبعة"


def test_a_locked_word_cannot_be_opened(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان", unsettled=1)
    word_at(page, 1).click()
    page.keyboard.type("خطأ")
    assert shown_lines(page) == ["واحد اثنان"]
    speaker.stop()


def test_selection_survives_every_message(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة أربعة")
    page.locator("#writing").click()
    page.keyboard.press("Control+Home")
    page.keyboard.press("Control+Shift+ArrowLeft")
    page.keyboard.press("Control+Shift+ArrowLeft")
    before = selection(page)
    assert before[0] == 0 and before[1] >= 9
    speaker.say("خمسة ستة", unsettled=1)
    speaker.say("سبعة")
    assert selection(page) == before
    page.keyboard.press("Delete")
    speaker.say("ثمانية")
    assert field_text(page).split() == "ثلاثة أربعة خمسة ستة سبعة ثمانية".split()
    speaker.stop()


def test_deleted_words_do_not_come_back(page, speaker):
    speaker.start()
    speaker.say("كلمة كلمة ثالثة", unsettled=1)
    word_at(page, 0).click()
    page.keyboard.press("Delete")
    speaker.send()  # as when late ink arrives: all words again
    speaker.say("رابعة")
    assert shown_lines(page) == ["كلمة ثالثة رابعة"]
    speaker.stop()
    assert shown_lines(page) == ["كلمة ثالثة رابعة"]


def test_everything_deleted_during_a_dictation(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة", unsettled=1)
    page.locator("#writing").click(position={"x": 60, "y": 300})
    page.keyboard.press("Control+a")
    page.keyboard.press("Delete")
    assert shown_lines(page) == ["ثلاثة"]
    speaker.say("أربعة")
    assert shown_lines(page) == ["ثلاثة أربعة"]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["واحد اثنان ثلاثة أربعة"]
    speaker.stop()


def test_typing_at_the_end_is_not_mixed_with_new_words(page, speaker):
    speaker.start()
    speaker.say("واحد")
    page.locator("#writing").click(position={"x": 60, "y": 300})
    page.keyboard.type(" بيـ")
    speaker.say("اثنان", unsettled=1)
    speaker.say("ثلاثة", unsettled=1)
    page.keyboard.type("دي")
    assert shown_lines(page) == ["واحد بيـدي اثنان ثلاثة"]
    page.keyboard.type(" ")
    speaker.say("أربعة")
    page.keyboard.type("أيضا")
    assert shown_lines(page) == ["واحد بيـدي أيضا اثنان ثلاثة أربعة"]
    speaker.stop()


@pytest.mark.parametrize("unsettled", [0, 1])
def test_a_line_typed_at_the_end(page, speaker, unsettled):
    """The user presses Enter behind the last settled word; the voice goes on in the new line."""
    speaker.start()
    speaker.say("واحد")
    page.locator("#writing").click(position={"x": 60, "y": 300})
    page.keyboard.press("Enter")
    speaker.say("اثنان", unsettled=unsettled)
    speaker.say("ثلاثة")
    page.keyboard.type("بيدي")
    assert shown_lines(page) == ["واحد", "بيدي اثنان ثلاثة"]
    speaker.stop()


def test_the_last_settled_word_is_changed_while_the_next_arrive(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة", unsettled=1)
    word_at(page, 1).click()
    page.keyboard.press("End")
    page.keyboard.press("Backspace")
    speaker.say("أربعة", unsettled=1)
    page.keyboard.press("Backspace")
    speaker.say("خمسة")
    page.keyboard.type("ين")
    assert shown_lines(page) == ["واحد اثنين ثلاثة أربعة خمسة"]
    speaker.stop()


def test_undo_during_a_dictation_keeps_the_new_words(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان")
    word_at(page, 0).click()
    page.keyboard.type("خطأ")
    speaker.say("ثلاثة أربعة", unsettled=1)
    page.keyboard.press("Enter")
    word_at(page, 1).click()
    page.keyboard.press("Delete")
    speaker.say("خمسة")
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["خطأ اثنان ثلاثة أربعة خمسة"]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["واحد اثنان ثلاثة أربعة خمسة"]
    page.keyboard.press("Control+y")
    page.keyboard.press("Control+y")
    speaker.say("ستة")
    assert shown_lines(page) == ["خطأ ثلاثة أربعة خمسة ستة"]
    speaker.stop()


def test_harakat_leave_the_cursor_and_the_users_words_alone(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة")
    word_at(page, 1).click()
    page.keyboard.type("بيدي")
    page.keyboard.press("Control+ArrowLeft")
    page.keyboard.press("ArrowLeft")
    inside = field_text(page)[:selection(page)[0]]
    assert inside.startswith("واحد بيدي ") and len(inside) > 10
    speaker.add_harakat(0, 2)
    speaker.send()  # the same words without harakat, for late ink
    assert shown_lines(page) == [f"{with_harakat('واحد')} بيدي {with_harakat('ثلاثة')}"]
    now = field_text(page)[:selection(page)[0]]
    assert "".join(letter for letter in now if letter != "\u064e") == inside
    speaker.stop()
    assert kept_text(page) == f"{with_harakat('واحد')} بيدي {with_harakat('ثلاثة')}"


def test_messages_while_a_phone_keyboard_puts_a_word_together(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان")
    page.locator("#writing").click(position={"x": 60, "y": 300})
    put = """(text) => {
      const field = document.querySelector('.typing');
      window.from ??= field.value.length;
      field.setRangeText(text, from, field.value.length, 'end');
      field.dispatchEvent(new InputEvent('input', { isComposing: true, bubbles: true }));
    }"""
    page.evaluate("document.querySelector('.typing').dispatchEvent(new CompositionEvent('compositionstart'))")
    page.evaluate(put, " بيـ")
    speaker.say("ثلاثة")
    speaker.add_harakat(0, 0)
    page.evaluate(put, " بيدي")
    speaker.say("أربعة", unsettled=1)
    page.evaluate("document.querySelector('.typing').dispatchEvent(new CompositionEvent('compositionend'))")
    page.wait_for_timeout(60)
    assert shown_lines(page) == [f"{with_harakat('واحد')} اثنان بيدي ثلاثة أربعة"]
    page.keyboard.type("!")
    assert field_text(page).split()[2] == "بيدي!"
    speaker.stop()


def test_view_stays_with_the_edit_and_follows_the_voice_afterwards(page, speaker):
    page.set_viewport_size({"width": 700, "height": 500})
    speaker.start()
    speaker.say(" ".join(["كلمة"] * 120))
    assert page.evaluate("sheet.scrollTop") > 100
    page.evaluate("sheet.scrollTop = 0")
    word_at(page, 2).click()
    page.keyboard.type("تص")
    for _ in range(4):
        speaker.say(" ".join(["أخرى"] * 10), unsettled=3)
        assert page.evaluate("sheet.scrollTop") == 0
    page.keyboard.press("Enter")
    # An edit at the bottom: the page grows, and the view waits until the word is finished.
    page.evaluate("sheet.scrollTop = sheet.scrollHeight")
    last = len(speaker.words) - 5
    word_at(page, last).click()
    top = page.evaluate("sheet.scrollTop")
    page.keyboard.type("نص")
    speaker.say(" ".join(["جديد"] * 30))
    assert page.evaluate("sheet.scrollTop") == top
    page.keyboard.press("Enter")
    speaker.say("نهاية")
    assert page.evaluate("sheet.scrollHeight - sheet.clientHeight - sheet.scrollTop") < 2
    speaker.stop()


def test_server_stops_during_an_edit(page, server):
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 8)
    word_at(page, 0).click()
    page.keyboard.type("نصف")
    server.stop()
    expect(page.locator("#message")).to_contain_text("Murmurink is not running")
    page.keyboard.type("ها")
    assert shown_lines(page)[0].startswith("نصفها عليكم")
    assert page.locator(".word.newest").count() == 0
    assert field_text(page) == shown_lines(page)[0]  # the last words are the user's now
    server.start()
    page.errors.clear()


def test_reload_during_an_edit_in_a_dictation(page, speaker):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة", unsettled=1)
    word_at(page, 0).click()
    page.keyboard.type("نصف")
    page.reload()
    expect(page.locator("#writing .word")).to_have_count(3)
    assert shown_lines(page) == ["نصف اثنان ثلاثة"]


def test_edited_words_in_ink_with_the_real_messages(page):
    """The normal stand-in speech, in ink, while words are corrected and deleted."""
    add_handwriting(page)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 8)
    word_at(page, 1).click()
    page.keyboard.type("بيدي")
    page.keyboard.press("Enter")
    word_at(page, 3).click()
    page.keyboard.press("Delete")
    wait_for_words(page, 16)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    assert shown_lines(page)[0].startswith("السلام بيدي هذا تجريبي يظهر أثناء الكلام، كلمة بعد كلمة وتبقى")
    expect(page.locator("#writing .word img")).to_have_count(page.locator("#writing .word").count())


@pytest.mark.parametrize("seed", range(4))
def test_random_edits_during_a_dictation(page, speaker, seed):
    """All dictated words arrive once, in order, after everything the user has typed or left."""
    chance = random.Random(seed)
    write(page, "قبل ذلك")
    speaker.start()
    user = "قبل ذلك"  # what a plain text field would hold
    spoken = 0
    settled = 0
    for _ in range(60):
        if chance.random() < 0.5:
            count = chance.randint(1, 3)
            unsettled = chance.randint(0, 3)
            speaker.say(" ".join(f"w{spoken + i}" for i in range(count)),
                        unsettled=max(0, min(unsettled, spoken + count - settled)))
            spoken += count
            grown = field_text(page)
            assert grown.startswith(user)
            new = [word["text"] for word in speaker.words if word["settled"]][settled:]
            assert grown[len(user):].split() == new
            settled += len(new)
            user = grown
        else:
            start = chance.randint(0, len(user))
            end = min(len(user), start + chance.choice([0, 0, 2, 6]))
            piece = chance.choice(["ا", "نص", " ", "\n", "", "نص جديد"])
            page.locator(".typing").focus()
            page.evaluate("([a, b]) => document.querySelector('.typing').setSelectionRange(a, b)", [start, end])
            paste(page, piece) if piece else page.keyboard.press("Delete")
            now = field_text(page)
            if piece:
                user = user[:start] + piece + user[end:]
            else:
                user = user[:start] + user[max(end, start + 1) if start == end else end:]
            assert now == user
        waiting = [word["text"] for word in speaker.words if not word["settled"]]
        shown = " ".join(shown_lines(page)).split()
        assert shown == user.split() + waiting
    speaker.stop()


def test_typing_before_the_next_frame_does_not_move_the_view(page, speaker):
    """A slow device draws late. The text field must already stand at the clicked word, or Firefox scrolls to its old place."""
    page.set_viewport_size({"width": 700, "height": 500})
    speaker.start()
    speaker.say(" ".join(["كلمة"] * 160))
    page.evaluate("sheet.scrollTop = 0")
    word_at(page, 2).click()
    page.wait_for_timeout(100)
    page.evaluate("sheet.scrollTop = sheet.scrollHeight")
    top = page.evaluate("sheet.scrollTop")
    page.evaluate("() => { const soon = requestAnimationFrame; window.requestAnimationFrame = (draw) => setTimeout(() => soon(draw), 400); }")
    word_at(page, len(speaker.words) - 5).click()
    page.keyboard.type("نص")
    page.wait_for_timeout(600)
    assert page.evaluate("sheet.scrollTop") == top
    speaker.stop()
