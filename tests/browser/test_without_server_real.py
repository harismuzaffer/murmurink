"""Everything real and nothing on a server: a photo is learned, a recording is recognised and written in that hand, all by
Firefox. The Android app does the same with the phone's own programs in the place of WebAssembly. Takes a few minutes."""
import json
from difflib import SequenceMatcher

import pytest
from playwright.sync_api import expect

from browser_tools import add_button, open_settings
from device_page import ENGINE_FILES, LEARNING_FILES, WEB, DeviceFiles
from test_page import WRITERS, shoot
from test_real_speech import PLAY, fold
from test_without_server import PHONE, check_requests

SAMPLE = WEB / "engine" / "samples"
needs_programs = pytest.mark.skipif(
    not (ENGINE_FILES / "manifest.json").exists() or not (LEARNING_FILES / "manifest.json").exists(),
    reason="Run once: uv run python browser/build.py, and browser/learning/build.py")


@pytest.fixture
def files():
    files = DeviceFiles({"/clip.wav": SAMPLE / "ar.wav"}, isolated=True)
    yield files
    files.stop()


@needs_programs
def test_from_a_photo_to_spoken_words_in_that_hand(firefox, files):
    context = firefox.new_context(viewport=PHONE, locale="en-US")
    page = context.new_page()
    page.asked, page.sockets, errors = [], [], []
    page.on("request", lambda request: page.asked.append((request.method, request.url)))
    page.on("websocket", lambda socket: page.sockets.append(socket.url))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda line: errors.append(line.text) if line.type == "error" else None)
    page.add_init_script("window.khattTryDevice = true")
    page.goto(files.address)
    expect(page.locator(".typing")).to_be_editable()

    add_button(page).click()
    page.locator("#photos").set_input_files(WRITERS / "modern_1" / "source_1.png")
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=400_000)
    shoot(page, "device_real_preview")
    page.get_by_label("Name").fill("Real hand")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#message")).to_contain_text("Real hand", timeout=20_000)

    open_settings(page)
    page.locator("#speech-choices label:has([name=harakat][value=on])").click()
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.locator("#speak").click()  # the first press downloads the language and the harakat
    expect(page.locator("#message")).to_contain_text("is ready", timeout=60_000)
    page.evaluate(PLAY)
    page.locator("#speak").click()
    for _ in range(600):
        if page.evaluate("Boolean(window.clipEnded)"):
            break
        page.wait_for_timeout(200)
    shown_before_the_end = page.locator("#writing .word").count()
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=60_000)
    page.wait_for_timeout(3000)  # late ink and harakat
    shoot(page, "device_real_speech")

    texts = page.evaluate("[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text)")
    spoken = json.loads((SAMPLE / "ar.json").read_text("utf-8"))["words"]
    spoken = [fold(word if isinstance(word, str) else word[0]) for word in spoken]
    alike = SequenceMatcher(None, [fold(text) for text in texts], spoken, autojunk=False).ratio()
    print(f"{len(texts)} words, {alike:.0%} as spoken, {shown_before_the_end} shown while speaking")
    assert alike > 0.7, texts
    assert shown_before_the_end > len(texts) / 2
    assert page.locator("#writing .word img").count() > 0.9 * len(texts)
    assert sum(any("\u064b" <= letter <= "\u0652" for letter in text) for text in texts) > len(texts) / 2
    check_requests(page, files)
    assert errors == []
    context.close()
