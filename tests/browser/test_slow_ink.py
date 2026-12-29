"""Ink that takes long: the words on the page keep the ink they have until the new one is there."""
import pytest
from playwright.sync_api import expect

from browser_tools import choose_handwriting
from scripted_server import Speaker, field_text, shown_lines, with_harakat, word_at, write
from test_layout import draw
from test_page import add_handwriting
from test_speech_options import pick

TEXT = " ".join(["ذهبنا في الصباح إلى البحر"] * 16)  # 80 words
IMAGES = "#writing .word img"

# Notes every word that is shown in the standard font, at every change of the page.
WATCH = """() => {
  window.inFont = new Set();
  const look = () => document.querySelectorAll('#writing .word').forEach((word) =>
    word.querySelector('img') || inFont.add(word.dataset.text));
  new MutationObserver(look).observe(document.getElementById('writing'), { subtree: true, childList: true });
}"""


class Pictures:
    """Holds back every picture until the test lets them go."""

    def __init__(self, page):
        self.page = page
        self.held = []
        page.route("**/ink.png*", self.held.append)

    def wait(self, count=1):
        while len(self.held) < count:
            self.page.wait_for_timeout(20)
        self.page.wait_for_timeout(300)  # longer than the page waits for a picture

    def let_go(self):
        self.page.unroute("**/ink.png*")
        for route in self.held:
            route.continue_()


def in_font(page):
    return page.evaluate("[...inFont]")


@pytest.fixture
def speaker(page):
    add_handwriting(page)
    return Speaker(page, harakat=True, fixes=True)


def fill(page, text=TEXT):
    write(page, text)
    expect(page.locator(IMAGES)).to_have_count(len(text.split()))
    page.locator("#speak").focus()


def test_switching_harakat_on_and_off(page, speaker):
    fill(page)
    page.evaluate(WATCH)
    pictures = Pictures(page)
    pick(page, "harakat", "on")
    pictures.wait()
    marked = " ".join(map(with_harakat, TEXT.split()))
    assert field_text(page) == marked  # what is saved and copied is the new text at once
    assert page.locator(IMAGES).first.get_attribute("alt") == "ذهبنا"
    pictures.let_go()
    expect(page.locator(IMAGES).first).to_have_attribute("alt", with_harakat("ذهبنا"))
    expect(page.locator(IMAGES).last).to_have_attribute("alt", with_harakat("البحر"))
    assert in_font(page) == []
    page.reload()  # forgets the pictures it has
    expect(page.locator(IMAGES)).to_have_count(80)
    page.evaluate(WATCH)
    pictures = Pictures(page)
    pick(page, "harakat", "off")
    page.wait_for_timeout(300)
    assert field_text(page) == TEXT
    pictures.let_go()
    expect(page.locator(IMAGES).last).to_have_attribute("alt", "البحر")
    assert in_font(page) == []


def test_another_handwriting(page, speaker):
    add_handwriting(page, "Second pen")
    fill(page)
    page.evaluate(WATCH)
    pictures = Pictures(page)
    old = page.locator(IMAGES).last.get_attribute("src")
    choose_handwriting(page, "My pen")
    pictures.wait()
    assert page.locator(IMAGES).last.get_attribute("src") == old
    pictures.let_go()
    expect(page.locator(IMAGES).last).not_to_have_attribute("src", old)
    assert in_font(page) == []


def test_harakat_while_speaking(page, speaker):
    speaker.start()
    speaker.say("السلم عليكم يا محمد", inks=draw(page, "السلم عليكم يا محمد".split()))
    speaker.fix(0, 1, "السلام", inks=draw(page, ["السلام"]))
    expect(page.locator(IMAGES)).to_have_count(4)
    expect(word_at(page, 0)).to_have_attribute("data-text", "السلام")
    page.evaluate(WATCH)
    marked = [with_harakat(word) for word in "السلام عليكم يا محمد".split()]
    inks = draw(page, marked)
    pictures = Pictures(page)
    entries = [{"id": i, "text": word, "ink": inks[i]} | ({"part": 0} if i == 0 else {}) for i, word in enumerate(marked)]
    speaker.send_harakat(entries)
    pictures.wait(4)
    assert shown_lines(page) == [" ".join(marked)]
    expect(page.locator(IMAGES)).to_have_count(4)
    pictures.let_go()
    expect(page.locator(IMAGES).last).to_have_attribute("alt", marked[-1])
    assert in_font(page) == []


def test_other_letters_are_shown_at_once(page, speaker):
    """Here the old ink would say something else."""
    speaker.start()
    speaker.say("كتب", unsettled=1, inks=draw(page, ["كتب"]))
    expect(page.locator(IMAGES)).to_have_count(1)
    inks = draw(page, ["كتاب"])
    pictures = Pictures(page)
    speaker.words = []
    speaker.say("كتاب", unsettled=1, inks=inks)
    pictures.wait()
    expect(page.locator(IMAGES)).to_have_count(0)
    assert word_at(page, 0).inner_text() == "كتاب"
    pictures.let_go()
    expect(page.locator(IMAGES)).to_have_attribute("alt", "كتاب")


def test_a_picture_that_never_comes(page, speaker):
    """The word must not go on without its harakat for good."""
    fill(page, "ذهبنا في")
    tries = []
    page.route("**/ink.png*", lambda route: (tries.append(route.request.url), route.abort()))
    pick(page, "harakat", "on")
    expect(page.locator(IMAGES)).to_have_count(0)
    assert word_at(page, 0).inner_text() == with_harakat("ذهبنا")
    assert len(tries) == 4  # each one twice
    page.errors.clear()
