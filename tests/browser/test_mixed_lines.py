"""Words of the other direction within a line stand in the order in which people read them."""
import numpy as np
import pytest
from playwright.sync_api import expect

from scripted_server import Speaker, field_text, shown_lines, word_at, write
from test_page import add_handwriting
from test_page_look import picture_difference
from test_speech_options import pick

LINES = [
    "We pray صلاة الجمعة together today",
    "صلاة الجمعة is on Friday, not صلاة العيد",  # begins in Arabic, so the line runs from right to left
    "They say صلاة الجمعة",
    "Read سورة الكهف 18 today and page 25.",
    "قرأت كتاب Harry Potter في البيت أمس",
    "اشتريت iPhone 15 Pro جديدا اليوم",
    "بعت 10 20 كتابا إلى New York أمس",
    "قال (Hello world) ثم iPhone 15 جديد.",
]

# The words from left to right, with their row: on the page, and as the browser itself orders the same plain text.
ORDERS = """(line) => {
  const element = document.querySelectorAll('#writing .line')[line];
  const words = [...element.querySelectorAll('.word')];
  const plain = document.createElement('div');
  plain.dir = element.dir;
  plain.style.cssText = 'position: fixed; top: 0; left: 0; white-space: nowrap; font: 20px serif';
  plain.textContent = words.map((word) => word.dataset.text).join(' ');
  document.body.append(plain);
  // Only the letters: a bracket or full stop may stand on the other side of its word.
  const place = (node, start, text) => {
    const [letters] = text.match(/[\\p{L}\\p{N}\\p{M}]+/u);
    const range = document.createRange();
    range.setStart(node, start + text.indexOf(letters));
    range.setEnd(node, start + text.indexOf(letters) + letters.length);
    return range.getBoundingClientRect().left;
  };
  let at = 0;
  const wanted = words.map((word) => {
    const { text } = word.dataset;
    at += text.length + 1;
    return place(plain.firstChild, at - text.length - 1, text);
  });
  plain.remove();
  const shown = words.map((word) =>
    word.querySelector('img')?.getBoundingClientRect().left ?? place(word.firstChild, 0, word.dataset.text));
  const sorted = (lefts) => words.map((word, i) => [lefts[i], word.dataset.text]).sort((a, b) => a[0] - b[0]).map(([, text]) => text);
  return [sorted(shown), sorted(wanted)];
}"""


@pytest.fixture(params=["text", "ink"])
def mixed(page, request):
    page.set_viewport_size({"width": 1920, "height": 990})
    if request.param == "ink":
        add_handwriting(page)
    write(page, "\n".join(LINES))
    page.locator("#speak").focus()
    if request.param == "ink":
        expect(page.locator("#writing .line").nth(0).locator("img")).to_have_count(2)
        expect(page.locator("#writing .line").nth(4).locator("img")).to_have_count(5)
    page.evaluate("document.fonts.ready")
    return page


def test_the_order_is_that_of_plain_text(mixed):
    for i, line in enumerate(LINES):
        shown, wanted = mixed.evaluate(ORDERS, i)
        assert shown == wanted, line
    assert shown_lines(mixed) == LINES
    assert "\u200f" not in field_text(mixed)


def test_the_saved_picture_is_the_same(mixed):
    difference = picture_difference(mixed)
    assert difference.mean() < 3 and np.percentile(difference, 99) < 30


def test_editing_a_word_in_the_middle(mixed):
    word_at(mixed, 2).click()
    mixed.keyboard.type("ركعتي")
    mixed.keyboard.press("Enter")
    assert shown_lines(mixed)[0] == "We pray ركعتي الجمعة together today"
    shown, wanted = mixed.evaluate(ORDERS, 0)
    assert shown == wanted
    # The cursor behind the first letters of a word of the other direction stands within that word.
    box = word_at(mixed, 3).bounding_box()
    mixed.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + box["height"] / 2)
    mixed.keyboard.press("Escape")
    expect(mixed.locator(".cursor")).to_be_visible()  # painted with the next frame
    cursor = mixed.locator(".cursor").bounding_box()
    assert box["x"] - 2 <= cursor["x"] <= box["x"] + box["width"] + 2


def test_while_speaking(page):
    speaker = Speaker(page, languages=["ar", "en"])
    pick(page, "language", "en")
    speaker.start()
    speaker.say("We pray صلاة", unsettled=2)
    speaker.say("الجمعة together", unsettled=1)
    shown, wanted = page.evaluate(ORDERS, 0)
    assert shown == wanted == ["We", "pray", "الجمعة", "صلاة", "together"]
    speaker.stop()
