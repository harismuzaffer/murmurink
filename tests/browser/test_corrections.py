"""Corrections of what was heard: made, suggested, taken back, and never at the cost of a word."""
import random

import pytest
from playwright.sync_api import expect

from browser_tools import open_more
from scripted_server import (Speaker, field_text, kept_text, press, selection, shown_lines, with_harakat, word_at,
                             write)
from test_layout import draw
from test_page import add_handwriting, shoot
from test_page_look import choose

GREETING = "السلم عليكم يا محمد"
RIGHT = "السلام عليكم"
BUBBLE = "#fix-bubble"


@pytest.fixture
def speaker(page):
    speaker = Speaker(page, fixes=True, harakat=True, languages=["ar", "en"])
    speaker.start()
    return speaker


def answer(page, name):
    page.locator(BUBBLE).get_by_role("button", name=name, exact=True).click()


def offered(page):
    return page.locator("#offer .offer-text")


def test_a_sure_fix_is_made_shown_and_taken_back_with_one_press(page, speaker):
    speaker.say(GREETING)
    speaker.fix(0, 2, RIGHT)
    assert shown_lines(page) == [f"{RIGHT} يا محمد"]
    expect(page.locator(".corrected")).to_have_count(2)
    expect(offered(page)).to_contain_text("السلم عليكم")
    expect(page.locator("#speak")).to_be_focused()
    page.locator("#offer").get_by_role("button", name="Undo").click()
    assert shown_lines(page) == [GREETING]
    expect(page.locator(".corrected, .suggested")).to_have_count(0)
    expect(page.locator("#message")).to_contain_text("Listening")
    speaker.fix(0, 2, RIGHT)  # the same words again
    speaker.say("السلم عليكم")
    speaker.fix(4, 6, RIGHT)  # the same mistake again
    assert shown_lines(page) == [f"{GREETING} السلم عليكم"]
    speaker.stop()
    assert kept_text(page) == f"{GREETING} السلم عليكم"


def test_a_fix_is_a_step_for_undo(page, speaker):
    speaker.say(GREETING)
    speaker.fix(0, 2, RIGHT)
    speaker.fix(3, 4, "أحمد", sure=False)
    word_at(page, 3).click()
    answer(page, "Yes")
    expect(page.locator(".typing")).to_be_focused()
    steps = [GREETING, f"{RIGHT} يا محمد", f"{RIGHT} يا أحمد"]
    assert shown_lines(page) == [steps[2]]
    for text in (steps[1], steps[0], steps[0]):
        page.keyboard.press("Control+z")
        assert shown_lines(page) == [text]
    for text in (steps[1], steps[2]):
        page.keyboard.press("Control+y")
        assert shown_lines(page) == [text]
    speaker.stop()
    assert shown_lines(page) == [steps[2]]


def test_an_unsure_fix_waits_for_an_answer(page, speaker):
    speaker.say(GREETING)
    speaker.fix(3, 4, "أحمد", sure=False)
    assert shown_lines(page) == [GREETING]
    expect(page.locator(".suggested")).to_have_count(1)
    expect(page.locator("#offer")).to_be_empty()
    word_at(page, 3).click()
    expect(page.locator(BUBBLE)).to_contain_text("Write")
    answer(page, "No")
    expect(page.locator(BUBBLE)).to_be_hidden()
    expect(page.locator(".suggested")).to_have_count(0)
    assert shown_lines(page) == [GREETING]


def test_a_marked_word_is_as_easy_to_edit_as_any(page, speaker):
    speaker.say(GREETING)
    speaker.fix(0, 2, RIGHT)
    speaker.fix(3, 4, "أحمد", sure=False)
    word_at(page, 3).click()
    page.keyboard.type("علي")
    expect(page.locator(BUBBLE)).to_be_hidden()
    page.keyboard.press("Enter")
    assert shown_lines(page) == [f"{RIGHT} يا علي"]
    word_at(page, 0).click()
    expect(page.locator(BUBBLE)).to_contain_text("Heard")
    page.keyboard.type("سلام")
    expect(page.locator(".corrected")).to_have_count(0)  # one word of the phrase is the user's now
    expect(page.locator("#offer")).to_be_empty()
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["سلام عليكم يا علي"]


def test_the_bubble_by_keyboard(page, speaker):
    speaker.say(GREETING)
    speaker.fix(3, 4, "أحمد", sure=False)
    page.locator(".typing").focus()
    page.keyboard.press("End")
    expect(page.locator(BUBBLE)).to_be_hidden()
    page.keyboard.press("ArrowRight")  # into the last word
    expect(page.locator(BUBBLE)).to_be_visible()
    expect(page.locator(".typing")).to_have_attribute("aria-describedby", "fix-bubble")
    page.keyboard.press("Tab")
    expect(page.locator(BUBBLE).get_by_role("button", name="Yes")).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".typing")).to_be_focused()
    page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["السلم عليكم يا أحمد"]
    expect(page.locator(".typing")).to_be_focused()
    expect(page.locator(BUBBLE)).to_be_hidden()


def test_removed_words_can_be_put_back(page, speaker):
    speaker.say("ذهبنا ذهبنا إلى البحر")
    speaker.fix(0, 1, "", reason="slip")
    assert shown_lines(page) == ["ذهبنا إلى البحر"]
    expect(offered(page)).to_contain_text("Removed")
    word_at(page, 0).click()  # nothing is before the gap, so the word after it has the mark
    answer(page, "Put back")
    assert shown_lines(page) == ["ذهبنا ذهبنا إلى البحر"]
    speaker.say("إلى الأزرق")
    speaker.fix(4, 5, "", sure=False, reason="slip")
    word_at(page, 4).click()
    expect(page.locator(BUBBLE)).to_contain_text("Remove")
    answer(page, "Yes")
    assert shown_lines(page) == ["ذهبنا ذهبنا إلى البحر الأزرق"]
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["ذهبنا ذهبنا إلى البحر إلى الأزرق"]


def test_words_of_the_user_are_never_changed(page, speaker):
    speaker.say("نعم نعم نعم نعم نعم نعم")  # by number, not by text
    word_at(page, 1).click()
    page.keyboard.type("لا")
    page.keyboard.press("Enter")
    word_at(page, 4).click()
    page.keyboard.press("Delete")
    for first in (0, 1, 3, 4):
        speaker.fix(first, first + 2, "خطأ خطأ")
    assert shown_lines(page) == ["نعم لا نعم نعم نعم"]
    speaker.fix(2, 3, "حسن")
    assert shown_lines(page) == ["نعم لا حسن نعم نعم"]


def test_lines_and_titles(page, speaker):
    press(page, "Title")
    speaker.say("السلم عليكم")
    press(page, "New line")
    speaker.say("قال قال محمد", unsettled=1)
    press(page, "New line")
    speaker.fix(0, 2, RIGHT)
    speaker.fix(1, 3, "خطأ")  # over the end of a line, and over an earlier fix
    speaker.fix(2, 3, "")
    assert shown_lines(page) == [f"# {RIGHT}", "قال محمد", ""]
    speaker.settle()
    speaker.say("جديد")
    assert shown_lines(page) == [f"# {RIGHT}", "قال محمد", "جديد"]
    speaker.fix(5, 6, "كلمتان جديدتان")
    speaker.stop()
    assert kept_text(page) == f"# {RIGHT}\nقال محمد\nكلمتان جديدتان"


def test_typing_goes_on_while_a_fix_arrives(page, speaker):
    speaker.say("السلم عليكم يا اخي")
    page.locator(".typing").focus()
    page.keyboard.press("Control+End")
    page.keyboard.type(" وأخ")
    speaker.fix(0, 2, "السلام الكبير عليكم")
    page.keyboard.type("تي")
    text = "السلام الكبير عليكم يا اخي وأختي"
    assert field_text(page) == text
    assert selection(page) == (len(text), len(text))
    speaker.say("العزيزة")
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["السلام الكبير عليكم يا اخي العزيزة"]  # the whole word in one step
    page.keyboard.press("Control+y")
    assert shown_lines(page) == [f"{text} العزيزة"]


def test_escape_takes_back_only_the_users_word(page, speaker):
    speaker.say(GREETING)
    word_at(page, 3).click()
    page.keyboard.type("عل")
    speaker.fix(0, 2, RIGHT)
    page.keyboard.type("ي")
    assert shown_lines(page) == [f"{RIGHT} يا علي"]
    page.keyboard.press("Escape")
    assert shown_lines(page) == [f"{RIGHT} يا محمد"]


def test_what_was_undone_can_be_done_again_after_a_fix(page, speaker):
    speaker.say(GREETING)
    word_at(page, 3).click()
    page.keyboard.type("علي")
    page.keyboard.press("Enter")
    page.keyboard.press("Control+z")
    speaker.fix(0, 2, RIGHT)
    page.keyboard.press("Control+y")
    assert shown_lines(page) == [f"{RIGHT} يا علي"]


def test_nothing_changes_under_the_users_fingers(page, speaker):
    speaker.say(GREETING)
    word_at(page, 0).click()
    speaker.fix(0, 2, RIGHT)
    assert shown_lines(page) == [GREETING]
    expect(page.locator(".suggested")).to_have_count(2)
    page.keyboard.type("السلامُ")
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["السلامُ عليكم يا محمد"]
    expect(page.locator(".suggested")).to_have_count(0)


def test_a_fix_waits_until_a_word_is_put_together(page, speaker):
    speaker.say(GREETING)
    page.locator(".typing").focus()
    page.keyboard.press("Control+End")
    page.evaluate("document.querySelector('.typing').dispatchEvent(new CompositionEvent('compositionstart'))")
    page.evaluate("""() => {
      const field = document.querySelector('.typing');
      field.setRangeText(' اه', field.value.length, field.value.length, 'end');
      field.dispatchEvent(new InputEvent('input'));
    }""")
    speaker.fix(0, 2, RIGHT)
    assert field_text(page) == f"{GREETING} اه"
    page.evaluate("document.querySelector('.typing').dispatchEvent(new CompositionEvent('compositionend'))")
    page.keyboard.type("لا")
    assert field_text(page) == f"{RIGHT} يا محمد اهلا"
    assert shown_lines(page) == [f"{RIGHT} يا محمد اهلا"]


def test_ink(page):
    add_handwriting(page)
    speaker = Speaker(page, fixes=True)
    ink = lambda text: draw(page, text.split())
    speaker.start()
    speaker.say(GREETING, inks=ink(GREETING))
    speaker.fix(0, 2, RIGHT, inks=ink(RIGHT))
    speaker.fix(3, 4, "أحمد", sure=False, inks=ink("أحمد"))
    expect(page.locator("#writing .word img")).to_have_count(4)
    expect(page.locator("#writing .word img").first).to_have_attribute("alt", "السلام")
    word_at(page, 3).click()
    answer(page, "Yes")
    expect(page.locator("#writing .word img").last).to_have_attribute("alt", "أحمد")
    page.keyboard.press("Control+z")
    expect(page.locator("#writing .word img").last).to_have_attribute("alt", "محمد")
    speaker.stop()
    page.locator("#handwriting").select_option("")
    expect(page.locator("#writing .word img")).to_have_count(0)
    page.keyboard.press("Tab")
    page.locator("#undo-edit").click()  # words from before the change of handwriting
    assert shown_lines(page) == [GREETING]
    expect(page.locator("#writing .word img")).to_have_count(0)


def with_harakat_on(page):
    page.evaluate("""localStorage.setItem('khatt-speech', '{"harakat":"on"}')""")
    speaker = Speaker(page, fixes=True, harakat=True)
    speaker.start()
    return speaker


def test_harakat_of_corrected_words(page):
    speaker = with_harakat_on(page)
    speaker.say(GREETING)
    speaker.fix(0, 2, "السلام الكبير عليكم")
    speaker.add_harakat_to_fix(0, "السلام الكبير عليكم")
    speaker.add_harakat(2, 3)
    marked = " ".join(map(with_harakat, "السلام الكبير عليكم يا محمد".split()))
    assert shown_lines(page) == [marked]
    expect(page.locator(".corrected")).to_have_count(3)
    assert speaker.asked == []
    page.locator("#offer").get_by_role("button", name="Undo").click()  # nobody has sent harakat for these
    first, second = with_harakat("السلم"), with_harakat("عليكم")
    expect(word_at(page, 0)).to_have_attribute("data-text", first)
    assert shown_lines(page) == [f"{first} {second} {with_harakat('يا')} {with_harakat('محمد')}"]
    assert speaker.asked == [GREETING.split()]
    page.keyboard.press("Tab")
    page.locator("#undo-edit").click()
    assert shown_lines(page) == [marked]


def test_harakat_of_an_accepted_word(page):
    speaker = with_harakat_on(page)
    speaker.say(GREETING)
    speaker.fix(3, 4, "أحمد", sure=False)
    speaker.add_harakat(0, 3)
    word_at(page, 3).click()
    answer(page, "Yes")
    expect(word_at(page, 3)).to_have_attribute("data-text", with_harakat("أحمد"))
    assert speaker.asked == ["السلم عليكم يا أحمد".split()]


def test_a_fix_after_the_final_text(page, speaker):
    speaker.say(GREETING)
    speaker.stop()
    speaker.fix(0, 2, RIGHT)
    assert shown_lines(page) == [f"{RIGHT} يا محمد"]
    page.locator("#clear").click()
    speaker.fix(3, 4, "خطأ")
    assert shown_lines(page) == [""]
    expect(page.locator("#undo")).to_be_visible()
    page.locator("#undo").click()
    assert shown_lines(page) == [f"{RIGHT} يا محمد"]


@pytest.mark.parametrize("seed", range(6))
def test_no_word_is_lost_or_doubled(page, speaker, seed):
    """Anything in any order; undoing all of it must give exactly the words that were heard."""
    chance = random.Random(seed)
    heard = 0
    for step in range(45):
        act = chance.choice(["say", "say", "sure", "sure", "unsure", "type", "correct", "undo", "redo", "answer", "line"])
        words = page.locator("#writing .word:not(.newest)").count()
        if act == "say" or words < 3:
            speaker.settle()
            speaker.say(" ".join(chance.choices(["نعم", "ثم", "قال", "بيت"], k=3)), unsettled=chance.randrange(2))
            heard = len(speaker.words) - 1
        elif act in ("sure", "unsure"):
            first = chance.randrange(heard)
            end = min(heard, first + chance.randint(1, 3))
            speaker.fix(first, end, chance.choice(["", "جديد", "جديد جدا"]) + (f" {step}" if chance.random() < .7 else ""),
                        sure=act == "sure")
        elif act == "type":
            page.locator(".typing").focus()
            page.keyboard.press(chance.choice(["Control+End", "ArrowLeft", "Home"]))
            page.keyboard.type(chance.choice(["س", " كتب", "ل "]))
        elif act == "correct":
            word_at(page, chance.randrange(words)).click()
            page.keyboard.type("صح")
            page.keyboard.press(chance.choice(["Enter", "Escape", "Tab"]))
        elif act in ("undo", "redo"):
            page.locator(f"#{act}-edit").click(force=True)
        elif act == "line":
            press(page, chance.choice(["New line", "Title"]))
        elif page.locator(".suggested, .corrected").count():
            page.locator(".suggested, .corrected").first.click()
            page.locator(f"{BUBBLE} button").first.click()
        assert " ".join(field_text(page).split()) == " ".join(
            page.locator("#writing .word:not(.newest)").evaluate_all("all => all.map(one => one.dataset.text)"))
    speaker.stop()
    for _ in range(200):
        if page.locator("#undo-edit").is_disabled():
            break
        page.locator("#undo-edit").click()
    assert field_text(page).split() == [word["text"] for word in speaker.words]
    for _ in range(200):
        if page.locator("#redo-edit").is_disabled():
            break
        page.locator("#redo-edit").click()


# --- Own words

def correct(page, number, text):
    word_at(page, number).click()
    page.keyboard.type(text)
    page.keyboard.press("Enter")


def test_offer_to_remember_a_word(page, speaker):
    speaker.say("قال مظهر لنا")
    correct(page, 1, "مظفر")
    expect(offered(page)).to_contain_text("مظفر")
    expect(page.locator(".typing")).to_be_focused()
    page.locator("#offer").get_by_role("button", name="Yes").click()
    expect(page.locator("#message")).to_contain_text("in your list")
    assert speaker.own_words == [{"text": "مظفر", "heard": ["مظهر"]}]
    speaker.say("ثم مظهرر")
    correct(page, 4, "مظفر")
    with page.expect_response(lambda answer: answer.request.method == "PUT"):
        page.locator("#offer").get_by_role("button", name="Yes").click()
    assert speaker.own_words == [{"text": "مظفر", "heard": ["مظهر", "مظهرر"]}]


def test_a_declined_word_is_not_offered_again(page, speaker):
    speaker.say("قال مظهر ثم مظهر")
    correct(page, 1, "مظفر")
    page.locator("#offer").get_by_role("button", name="No").click()
    correct(page, 3, "مظفر")
    expect(page.locator("#offer")).to_be_empty()
    speaker.stop()
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    speaker.start()
    speaker.say("مظهر")
    correct(page, 4, "مظفر")
    expect(page.locator("#offer")).to_be_empty()
    assert speaker.own_words == []


def test_what_is_not_a_respelling_is_not_offered(page, speaker):
    speaker.say("ذهب محمد إلى السوق")
    correct(page, 1, "إبراهيم")  # a change of mind
    correct(page, 3, "السوقُ")  # only a mark
    word_at(page, 0).click()
    page.keyboard.type("ذهبت")
    page.keyboard.press("Escape")  # taken back
    page.keyboard.press("Control+End")
    page.keyboard.type(" الكبيرر")  # never heard
    correct(page, 4, "الكبير")
    expect(page.locator("#offer")).to_be_empty()


def test_correction_without_a_box(page, speaker):
    speaker.say("قال مظهر لنا")
    page.locator(".typing").focus()
    page.keyboard.press("Control+Home")
    for _ in range(7):
        page.keyboard.press("ArrowLeft")
    page.keyboard.press("Backspace")
    page.keyboard.type("ف")
    assert shown_lines(page) == ["قال مظفر لنا"]
    expect(page.locator("#offer")).to_be_empty()  # still in the word
    page.keyboard.press("End")
    expect(offered(page)).to_contain_text("مظفر")


def test_an_offer_goes_away_by_itself(page, speaker):
    speaker.say("قال مظهر لنا")
    correct(page, 1, "مظفر")
    expect(offered(page)).to_be_visible()
    expect(page.locator("#offer")).to_be_empty(timeout=11000)
    expect(page.locator("#message")).to_be_visible()


def open_words(page):
    page.locator("#speech-settings").click()
    page.locator("#own-words").click()
    expect(page.locator("#words-dialog")).to_be_visible()


def test_the_list_of_own_words(page):
    speaker = Speaker(page, fixes=True, own_words=["Khatt"])
    open_words(page)
    expect(page.locator("#new-word")).to_be_focused()
    page.keyboard.type("  أم   أحمد ")
    page.keyboard.press("Enter")
    rows = page.locator("#own-list li")
    expect(rows).to_have_count(2)
    expect(rows.first).to_contain_text("أم أحمد")
    rows.first.get_by_role("button", name="Delete").click()
    expect(rows.first).to_contain_text("was deleted")
    assert [one["text"] for one in speaker.own_words] == ["Khatt"]
    page.keyboard.press("Enter")  # Undo has the keyboard
    expect(rows.first.get_by_role("button", name="Delete")).to_be_focused()
    assert [one["text"] for one in speaker.own_words] == ["Khatt", "أم أحمد"]
    page.route("**/api/words", lambda route: route.fulfill(status=400, json={"code": "bad_own_words", "message": "Too many"}))
    page.locator("#new-word").fill("x")
    page.keyboard.press("Enter")
    expect(page.locator("#words-dialog .problem")).to_contain_text("at most 500 words")
    expect(page.locator("#new-word")).to_have_value("x")
    page.errors.clear()


def test_the_switch(page):
    speaker = Speaker(page, fixes=True)
    speaker.start()
    speaker.stop()
    assert speaker.starts[-1]["fixes"] is True
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label:has(input[name=fixes][value=off])").click()
    page.keyboard.press("Escape")
    speaker.start()
    speaker.say("قال مظهر لنا")
    correct(page, 1, "مظفر")
    expect(page.locator("#offer")).to_be_empty()
    speaker.stop()
    assert speaker.starts[-1]["fixes"] is False
    Speaker(page, harakat=True)  # a server without corrections
    page.locator("#speech-settings").click()
    expect(page.locator("#speech-menu [name=fixes], #own-words")).to_have_count(0)


# --- How it looks

PLACES = """() => ['#sheet', '#layout-tools', '#speak', '#page-tools', '#writing .word:nth-of-type(6)'].map((one) => {
  const { x, y, width, height } = document.querySelector(one).getBoundingClientRect();
  return [x, y, width, height].map(Math.round);
})"""


@pytest.mark.parametrize("language", ["en", "ar"])
@pytest.mark.parametrize("width, height, background", [(1920, 1000, "white"), (1366, 768, "dark"), (375, 740, "white")])
def test_nothing_moves(page, language, width, height, background):
    page.set_viewport_size({"width": width, "height": height})
    if language == "ar":
        open_more(page)
        page.locator("#language").click()
    speaker = Speaker(page, fixes=True, harakat=True, languages=["ar", "en", "ur"])
    choose(page, background=background)
    speaker.start()
    speaker.say("قال قال مظهر السلم عليكم يا محمد ذهبنا إلى البحر")
    before = page.evaluate(PLACES)
    speaker.fix(6, 7, "الأستاذ الكبير أحمد بن مظفر", sure=False)
    word_at(page, 6).click()
    expect(page.locator(BUBBLE)).to_be_visible()
    bubble, sheet = page.locator(BUBBLE).bounding_box(), page.locator("#sheet").bounding_box()
    assert bubble["x"] >= sheet["x"] and bubble["x"] + bubble["width"] <= sheet["x"] + sheet["width"]
    shoot(page, f"suggestion_{language}_{width}")
    page.keyboard.press("Escape")
    correct(page, 2, "مظفر")
    expect(offered(page)).to_be_visible()
    shoot(page, f"own_word_offer_{language}_{width}")
    assert page.evaluate(PLACES)[:4] == before[:4]
    speaker.fix(3, 5, RIGHT)
    speaker.fix(0, 1, "")
    shoot(page, f"corrected_{language}_{width}")
    assert page.evaluate(PLACES)[:4] == before[:4]
    assert page.evaluate("document.documentElement.scrollWidth") <= width
    speaker.stop()
    page.locator("#own-words").evaluate("button => button.click()")
    page.locator("#new-word").fill("Khatt")
    page.keyboard.press("Enter")
    expect(page.locator("#own-list li")).to_have_count(1)
    shoot(page, f"own_words_{language}_{width}")
