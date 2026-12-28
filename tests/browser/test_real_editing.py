"""Editing during a dictation, harakat and English with the real parts, where they are installed."""
from pathlib import Path

import pytest
from playwright.sync_api import expect

from browser_tools import wait_for_words
from scripted_server import field_text, shown_lines, word_at
from test_page import shoot
from test_real_speech import CLIPS, PLAY
from test_speech_options import pick
from written_pages import learn_real_hand, needs_written_pages

pytestmark = pytest.mark.real_parts
ENGLISH = Path(__file__).resolve().parents[2] / "testdata" / "speech" / "languages" / "en_fleurs_1.wav"
HARAKAT = set("\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652")


def play(page, clip):
    page.route("**/clip.wav", lambda route: route.fulfill(path=clip, content_type="audio/wav"))
    page.evaluate(PLAY)


def offered(page):
    return page.evaluate("fetch('/api/abilities').then((answer) => answer.json())")


@needs_written_pages
def test_correct_and_delete_while_harakat_arrive(page):
    learn_real_hand(page)
    if not offered(page)["harakat"]:
        pytest.skip("the harakat model is not installed")
    pick(page, "harakat", "on")
    play(page, CLIPS / "natural.wav")
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 10)
    word_at(page, 1).click()
    page.keyboard.type("بيدي")
    page.keyboard.press("Enter")
    third = word_at(page, 2).get_attribute("data-text")
    word_at(page, 2).click()
    page.keyboard.press("Delete")
    wait_for_words(page, 25)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=15000)
    page.wait_for_timeout(2500)  # the last harakat
    text = " ".join(shown_lines(page))
    print("\n", text)
    words = text.split()
    assert words[1] == "بيدي" and words[2] != third
    assert HARAKAT & set(words[0]) and HARAKAT & set(words[-1])
    assert field_text(page).split() == words
    expect(page.locator("#writing .word img")).to_have_count(page.locator("#writing .word").count())
    shoot(page, "real_harakat")
    pick(page, "harakat", "off")
    expect(page.locator("#message")).to_have_text("Harakat removed.")
    print(" ".join(shown_lines(page)))


@pytest.mark.skipif(not ENGLISH.exists(), reason="needs testdata/speech/languages")
def test_english(page):
    if "en" not in offered(page)["languages"]:
        pytest.skip("the English model is not installed")
    pick(page, "language", "en")
    play(page, ENGLISH)
    page.get_by_role("button", name="Start speaking").click()
    while not page.evaluate("window.clipEnded === true"):
        page.wait_for_timeout(100)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=15000)
    print("\n", shown_lines(page))
    assert page.locator("#writing .word").count() > 3
    assert page.locator("#writing .line").first.get_attribute("dir") == "ltr"
    shoot(page, "real_english")


def dictate(page):
    """Say the whole clip and wait for what comes after the last word: corrections and harakat."""
    page.evaluate("window.clipEnded = false")
    page.evaluate(PLAY)
    page.get_by_role("button", name="Start speaking").click()
    while not page.evaluate("window.clipEnded === true"):
        page.wait_for_timeout(100)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=15000)
    page.wait_for_timeout(2500)


@needs_written_pages
def test_an_own_word_with_ink_and_harakat(page):
    learn_real_hand(page)
    if not offered(page).get("fixes"):
        pytest.skip("this server corrects nothing")
    if offered(page)["harakat"]:
        pick(page, "harakat", "on")
    page.route("**/clip.wav", lambda route: route.fulfill(path=CLIPS / "natural.wav", content_type="audio/wav"))
    dictate(page)
    heard = page.evaluate("""async () => {
      const { withoutHarakat } = await import('/static/tokens.js');
      return [...document.querySelectorAll('#writing .word')].map((word) => withoutHarakat(word.dataset.text));
    }""")
    print("\n", " ".join(shown_lines(page)), page.locator(".corrected, .suggested").count())
    long = next(word for word in heard if len(word) > 5 and heard.count(word) == 1)
    page.evaluate("""(heard) => fetch('/api/words', { method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ words: [{ text: 'خطاط جميل', heard: [heard] }] }) })""", long)
    page.locator("#clear").click()
    dictate(page)
    text = " ".join(shown_lines(page))
    print(long, "\n", text)
    corrected = page.locator(".corrected")
    plain = "".join(letter for letter in " ".join(corrected.evaluate_all("all => all.map(one => one.dataset.text)"))
                    if letter not in HARAKAT)
    assert "خطاط جميل" in plain
    expect(page.locator("#writing .word img")).to_have_count(page.locator("#writing .word").count())
    shoot(page, "real_own_word")
    corrected.first.click()
    page.locator("#fix-bubble button").first.click()
    page.wait_for_timeout(1500)
    print(" ".join(shown_lines(page)))
    assert len(shown_lines(page)[0].split()) == len(text.split()) - 1
