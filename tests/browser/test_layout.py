"""Titles, new lines and paragraphs: with the buttons, by hand, stored, copied and in the saved picture."""
import io
import random

import numpy as np
import pytest
from PIL import Image
from playwright.sync_api import expect

from browser_tools import open_more
from scripted_server import Speaker, field_text, kept_text, press, shown_lines, word_at, write
from test_page import add_handwriting, shoot
from test_page_look import LOOKS, choose

ESSAY = "# رحلة إلى البحر\n\nذهبنا في الصباح\nثم عدنا"

# Baselines of all words in ink, relative to the ruled lines: whole numbers are on a line.
ON_LINES = """() => {
  const writing = document.getElementById("writing");
  const top = writing.getBoundingClientRect().top;
  const style = getComputedStyle(writing);
  const first = parseFloat(style.getPropertyValue("--first-baseline")), pitch = parseFloat(style.lineHeight);
  return [...writing.querySelectorAll(".word img")].map((picture) => {
    const box = picture.getBoundingClientRect();
    return (box.bottom + parseFloat(getComputedStyle(picture).marginBottom) - top - first) / pitch;
  });
}"""


def draw(page, words):
    """Ink for these words from the server, as it would come with the dictation."""
    return page.evaluate("""async (words) => {
      const id = document.querySelector('#own-hands input:checked').value.split(':')[1];
      const answer = await fetch(`/api/handwritings/${id}/words`, { method: 'POST',
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ words }) });
      return answer.json();
    }""", [{"text": word, "seed": 0} for word in words])


def say_essay(page, speaker, inks=lambda text: None):
    """With the buttons between the phrases, as a user would do it."""
    arabic = page.evaluate("document.documentElement.lang") == "ar"
    line, paragraph, title = ("سطر جديد", "فقرة جديدة", "عنوان") if arabic else ("New line", "New paragraph", "Title")
    press(page, title)
    speaker.say("رحلة إلى البحر", inks=inks("رحلة إلى البحر"))
    press(page, paragraph)
    speaker.say("ذهبنا في الصباح", inks=inks("ذهبنا في الصباح"))
    press(page, line)
    speaker.say("ثم عدنا", inks=inks("ثم عدنا"))


@pytest.fixture
def speaker(page):
    return Speaker(page)


def test_layout_is_shown_kept_and_copied(page, speaker):
    speaker.start()
    say_essay(page, speaker)
    speaker.stop()
    assert "\n".join(shown_lines(page)) == ESSAY
    page.evaluate("() => { navigator.clipboard.writeText = async (text) => { window.copied = text } }")
    page.get_by_role("button", name="Copy text").click()
    expect(page.locator("#message")).to_have_text("Text copied.")
    assert page.evaluate("copied") == ESSAY
    assert kept_text(page) == ESSAY
    page.reload()
    expect(page.locator("#writing .word")).to_have_count(8)
    assert "\n".join(shown_lines(page)) == ESSAY


def test_buttons_show_where_the_next_word_goes(page, speaker):
    title = page.get_by_role("button", name="Title")
    speaker.start()
    speaker.say("أول ثان", unsettled=1)
    expect(page.locator(".pending")).to_have_count(0)
    press(page, "New paragraph")
    assert shown_lines(page) == ["أول ثان", "", ""]
    expect(page.locator(".pending")).to_be_visible()
    press(page, "Title")
    assert shown_lines(page) == ["أول ثان", "", "# "]
    expect(title).to_have_attribute("aria-pressed", "true")
    press(page, "Title")
    expect(title).to_have_attribute("aria-pressed", "false")
    press(page, "Title")
    speaker.say("ثالث", unsettled=2)
    expect(page.locator(".pending")).to_have_count(0)
    assert shown_lines(page) == ["أول ثان", "", "# ثالث"]
    press(page, "New line")
    expect(title).to_have_attribute("aria-pressed", "false")
    speaker.stop()
    # The empty line is there for the next recording.
    speaker.start()
    speaker.say("نص")
    speaker.stop()
    assert shown_lines(page) == ["أول ثان", "", "# ثالث", "نص"]


def test_buttons_when_stopped(page):
    write(page, "نص")
    page.locator("#speak").focus()
    press(page, "New line")
    press(page, "Title")
    assert shown_lines(page) == ["نص", "# "]
    assert page.locator("#speak").evaluate("(button) => button === document.activeElement")
    page.get_by_role("button", name="Undo the last change").click()
    assert shown_lines(page) == ["نص", ""]
    page.get_by_role("button", name="Undo the last change").click()
    assert shown_lines(page) == ["نص"]
    page.get_by_role("button", name="Do it again").click()
    assert shown_lines(page) == ["نص", ""]


@pytest.mark.parametrize("name, lines", [("New line", 1), ("New paragraph", 2)])
def test_buttons_at_the_cursor(page, speaker, name, lines):
    speaker.start()
    speaker.say("واحد اثنان ثلاثة أربعة", unsettled=1)
    word_at(page, 1).click()  # a selected word is not replaced, but starts the new line
    press(page, name)
    expected = ["واحد", *[""] * (lines - 1)]
    assert shown_lines(page) == [*expected, "اثنان ثلاثة أربعة"]
    expect(page.locator(".typing")).to_be_focused()
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    page.keyboard.type("و")
    speaker.say("خمسة")
    assert shown_lines(page) == [*expected, "واثنان ثلاثة أربعة خمسة"]
    press(page, "Title")
    assert shown_lines(page) == [*expected, "# واثنان ثلاثة أربعة خمسة"]
    for _ in range(3):
        page.keyboard.press("Control+z")
    assert shown_lines(page) == ["واحد اثنان ثلاثة أربعة خمسة"]
    speaker.stop()


def test_buttons_by_keyboard_act_where_the_cursor_was(page):
    write(page, "أول ثان\nثالث")
    page.keyboard.press("Control+Home")
    for _ in range(4):  # Undo, New line, New paragraph, Title
        page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Title")).to_be_focused()
    page.keyboard.press("Space")
    assert shown_lines(page) == ["# أول ثان", "ثالث"]


# What was shown when the button was pressed, what the recogniser makes of it, and the line before the break.
@pytest.mark.parametrize("shown, then, first, second", [
    ("ثلاثة أربعة", "ثلاثة أربعة خمسة", "ثلاثة أربعة", "خمسة"),
    ("ذهبنا إلى ال", "ذهبنا إلى المدرسة ثم", "ذهبنا إلى المدرسة", "ثم"),  # a half spoken word
    ("ذهبنا إلي", "ذهبنا إلى، البيت", "ذهبنا إلى،", "البيت"),
    ("في البيت", "فيالبيت الكبير", "فيالبيت", "الكبير"),  # joined
    ("عبدالله", "عبد الله جاء", "عبد الله", "جاء"),  # split
    ("كلام", "شيء آخر", "شيء", "آخر"),  # changed completely
    ("كلمة كلمة", "كلمة كلمة كلمة", "كلمة كلمة", "كلمة"),
    ("واحد اثنان", "واحد", "واحد", ""),  # taken back
])
def test_a_break_stays_when_the_words_before_it_change(page, speaker, shown, then, first, second):
    speaker.start()
    speaker.say("بداية")
    speaker.say(shown, unsettled=len(shown.split()))
    press(page, "New line")
    speaker.correct(then, unsettled=len(then.split()))
    assert shown_lines(page) == [f"بداية {first}", second]
    speaker.stop()
    assert shown_lines(page) == [f"بداية {first}", second]


def test_words_on_both_sides_of_a_break_change(page, speaker):
    speaker.start()
    speaker.say("في البيت", unsettled=2)
    press(page, "New paragraph")
    speaker.say("كت", unsettled=3)
    speaker.correct("فيالبيت كتاب جد", unsettled=3)
    assert shown_lines(page) == ["فيالبيت", "", "كتاب جد"]
    press(page, "New line")
    speaker.correct("في البيت كتاب جديد هنا", unsettled=4)
    assert shown_lines(page) == ["في", "البيت", "", "كتاب جديد", "هنا"] or \
        shown_lines(page) == ["في البيت", "", "كتاب جديد", "هنا"]
    assert " ".join(shown_lines(page)).split() == "في البيت كتاب جديد هنا".split()
    page.get_by_role("button", name="Undo the last change").click()
    assert shown_lines(page)[-1] == "كتاب جديد هنا"
    speaker.settle()
    page.get_by_role("button", name="Undo the last change").click()
    assert shown_lines(page) == ["في البيت كتاب جديد هنا"]
    page.get_by_role("button", name="Do it again").click()
    assert shown_lines(page) == ["في البيت", "", "كتاب جديد هنا"]
    speaker.stop()


def test_enter_is_a_new_line_and_not_the_stop_button(page, speaker):
    speaker.start()  # with a click, so the Stop button has the focus
    speaker.say("أول ثان", unsettled=1)
    expect(page.locator("#speak")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    speaker.say("ثالث")
    assert shown_lines(page) == ["أول ثان", "ثالث"]
    page.locator("#speak").evaluate("(button) => button.blur()")
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    speaker.say("رابع")
    assert shown_lines(page) == ["أول ثان", "ثالث", "", "رابع"]
    speaker.stop()


def test_random_presses_while_the_recogniser_changes_its_mind(page, speaker):
    """No word is lost, doubled or moved, whatever happens to the breaks."""
    chance = random.Random(3)
    speaker.start()
    breaks = 0
    for i in range(80):
        action = chance.random()
        waiting = [word["text"] for word in speaker.words if not word["settled"]]
        if action < 0.3:
            speaker.say(f"كلمة{i}", unsettled=chance.randint(0, min(4, len(waiting) + 1)))
        elif action < 0.6 and waiting:
            place = chance.randrange(len(waiting))
            kind = chance.choice(["change", "split", "join", "drop"])
            if kind == "change":
                waiting[place] = f"غير{i}"
            elif kind == "split":
                waiting[place:place + 1] = [waiting[place][:3], waiting[place][3:] or "ا"]
            elif kind == "join":
                waiting[place:place + 2] = ["".join(waiting[place:place + 2])]
            else:
                del waiting[place]
            speaker.correct(" ".join(waiting), unsettled=len(waiting))
        elif action < 0.8:
            name = chance.choice(["New line", "New paragraph"])
            press(page, name)
            breaks += 1
        elif action < 0.9:
            press(page, "Title")
        elif page.locator("#undo-edit").is_enabled():
            page.locator("#undo-edit").click()
        assert " ".join(shown_lines(page)).replace("# ", "").split() == [word["text"] for word in speaker.words]
    assert breaks > 5
    before = shown_lines(page)
    speaker.stop()
    assert shown_lines(page) == before
    while page.locator("#undo-edit").is_enabled():
        page.locator("#undo-edit").click()
    assert shown_lines(page) == [" ".join(word["text"] for word in speaker.words)]


def test_make_a_line_a_title_and_normal_again(page):
    write(page, "أول\nثان\nثالث")
    button = page.get_by_role("button", name="Title")
    word_at(page, 1).click()
    expect(button).to_have_attribute("aria-pressed", "false")
    button.click()
    assert shown_lines(page) == ["أول", "# ثان", "ثالث"]
    expect(button).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Control+z")
    assert shown_lines(page) == ["أول", "ثان", "ثالث"]
    page.keyboard.press("Control+y")
    button.click()
    assert shown_lines(page) == ["أول", "ثان", "ثالث"]
    page.keyboard.press("Control+a")
    button.click()
    assert shown_lines(page) == ["# أول", "# ثان", "# ثالث"]


def test_titles_follow_their_words(page):
    write(page, "# عنوان طويل\nنص")
    assert field_text(page) == "عنوان طويل\nنص"
    page.keyboard.press("Control+Home")
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["", "# عنوان طويل", "نص"]
    page.keyboard.press("Backspace")
    assert shown_lines(page) == ["# عنوان طويل", "نص"]
    page.keyboard.press("End")
    page.keyboard.press("Enter")
    assert shown_lines(page) == ["# عنوان طويل", "", "نص"]
    page.keyboard.press("Backspace")
    page.keyboard.press("Delete")
    assert shown_lines(page) == ["# عنوان طويلنص"]


@pytest.mark.parametrize("look", LOOKS)
def test_everything_stands_on_the_ruled_lines(page, look):
    add_handwriting(page)
    choose(page, **look)
    page.set_viewport_size({"width": 500, "height": 900})
    write(page, "# عنوان طويل جدا لا يتسع له سطر واحد في الصفحة\nنص عادي\n\n# عنوان\nنص")
    page.locator("#speak").focus()
    expect(page.locator("#writing .word img")).to_have_count(page.locator("#writing .word").count())
    places = page.evaluate(ON_LINES)
    print(places)
    assert all(abs(place - round(place)) < 0.01 for place in places)
    rows = sorted({round(place) for place in places})
    assert rows[0] == 1 and rows[1] == 3  # each line of a title takes two ruled lines


@pytest.mark.parametrize("ink", ["standard font", "ink"])
@pytest.mark.parametrize("look", [LOOKS[0], LOOKS[3]])
def test_saved_picture_has_the_same_layout(page, look, ink):
    if ink == "ink":
        add_handwriting(page)
    choose(page, **look)
    write(page, ESSAY + "\nHello big world, مرحبا\n")
    page.locator("#speak").focus()
    page.mouse.move(5, 5)
    page.wait_for_timeout(600)
    screen = Image.open(io.BytesIO(page.locator("#writing").screenshot())).convert("RGB")
    with page.expect_download() as download:
        page.get_by_role("button", name="Save picture").click()
    saved = Image.open(download.value.path()).convert("RGB")
    saved = saved.resize((screen.width, round(saved.height * screen.width / saved.width)), Image.Resampling.BOX)
    height = min(saved.height, screen.height) - 2
    small = (screen.width // 6, height // 6)
    pair = [np.asarray(image.crop((0, 0, screen.width, height)).resize(small, Image.Resampling.BOX), float)
            for image in (screen, saved)]
    difference = np.abs(pair[0] - pair[1]).max(axis=2)
    print(f"{ink} {look}: mean {difference.mean():.2f}, 99th percentile {np.percentile(difference, 99):.0f}")
    assert difference.mean() < 3 and np.percentile(difference, 99) < 30


@pytest.mark.parametrize("width, height", [(1280, 800), (1366, 768), (375, 720)])
@pytest.mark.parametrize("language", ["en", "ar"])
def test_look_of_an_essay(page, width, height, language):
    page.set_viewport_size({"width": width, "height": height})
    add_handwriting(page)
    if language == "ar":
        open_more(page)
        page.locator("#language").click()
    speaker = Speaker(page)
    shoot(page, f"empty_{language}_{width}")
    speaker.start()
    say_essay(page, speaker, lambda text: draw(page, text.split()))
    press(page, "سطر جديد" if language == "ar" else "New line")
    page.wait_for_timeout(400)
    shoot(page, f"essay_live_{language}_{width}")
    assert page.evaluate("sheet.scrollWidth <= sheet.clientWidth")
    speaker.stop()
    word_at(page, 4).click()
    page.wait_for_timeout(400)
    shoot(page, f"essay_{language}_{width}")
