"""The website without a server's help (`--on-device`): downloads, later visits, new versions, and what leaves the browser."""
import base64
import io
import json
import re
import subprocess
import wave
import zipfile
from difflib import SequenceMatcher

import pytest
from playwright.sync_api import Error, expect

from browser_tools import OWN, SWITCHES, add_button, choose_handwriting, open_handwritings, open_settings, show_in
from conftest import PROJECT, STAND_INS, Server
from murmurink.handwriting import imitation
from murmurink.server.app import ENGINE_FILES, LEARNING_FILES, WEB
from on_device_site import Site, copy_of_web, way
from scripted_server import shown_lines, write
from test_page import WRITERS, shoot
from test_real_speech import fold
from test_without_server import PHONE, from_a_public_page, hand  # noqa: F401  (a fixture)

pytestmark = pytest.mark.skipif(
    not (ENGINE_FILES / "manifest.json").exists() or not (LEARNING_FILES / "manifest.json").exists(),
    reason="Run once: uv run python browser/build.py, and browser/learning/build.py")

PHOTO = WRITERS / "modern_1" / "source_1.png"
SAMPLE = WEB / "engine" / "samples"
# Replaces the microphone by a recording, which comes from the test and not from an address.
PLAY = """(recording) => {
  const data = Uint8Array.from(atob(recording), (c) => c.charCodeAt(0)).buffer;
  navigator.mediaDevices.getUserMedia = async () => {
    window.clipEnded = false;
    const context = new AudioContext();
    const source = new AudioBufferSourceNode(context, { buffer: await context.decodeAudioData(data.slice(0)) });
    const microphone = context.createMediaStreamDestination();
    source.connect(microphone);
    source.onended = () => { window.clipEnded = true; };
    source.start(context.currentTime + 0.3);
    return microphone.stream;
  };
}"""


@pytest.fixture
def open_site(playwright, tmp_path):
    """Starts the site and its Firefox. Each test gets a browser that has never been there."""
    opened = []

    def start(*options, web=None, **preferences):
        site = Site(tmp_path / "data", *options, web=web)
        opened.append(site)
        browser = playwright.firefox.launch(**way(site, **preferences))
        opened.append(browser)
        site.context = browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US", accept_downloads=True)
        return site

    yield start
    for one in reversed(opened):
        one.close() if hasattr(one, "close") else one.stop()


def visit(site, prepare="() => {}"):
    """A new tab with the page. The page may ask itself to reload when it is opened, for a new version."""
    page = site.context.new_page()
    page.set_default_timeout(20_000)
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.add_init_script(f"({SWITCHES})(); ({prepare})()")
    page.goto(site.address)
    expect(page.locator(".typing")).to_be_editable()
    return page


def message(page):
    return page.locator("#message")


def wait_until_kept(page):
    """The page itself is in the browser's cache."""
    page.evaluate("navigator.serviceWorker.ready.then(() => true)")
    until(page, "navigator.serviceWorker.controller !== null")


def download_arabic(page):
    page.locator("#speak").click()
    expect(message(page)).to_contain_text("is ready", timeout=60_000)


def dictate(page, language="ar", seconds=None):
    """Plays the public recording to the page as if it were spoken. Returns how much of it was understood."""
    speak(page, (SAMPLE / f"{language}.wav").read_bytes(), seconds)
    texts, spoken = written(page), words_of(language)
    if seconds:
        spoken = spoken[:len(texts)]
    return alike(texts, spoken)


def speak(page, recording: bytes, seconds=None):
    """Plays a recording to the page, from Start to the last words."""
    page.evaluate(PLAY, base64.b64encode(recording).decode())
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    waited = 0
    while not page.evaluate("window.clipEnded") and (seconds is None or waited < seconds):
        page.wait_for_timeout(200)
        waited += 0.2
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=60_000)


def written(page) -> list[str]:
    return [fold(text).lower() for text in page.evaluate(
        "[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text)")]


def words_of(language) -> list[str]:
    spoken = json.loads((SAMPLE / f"{language}.json").read_text("utf-8"))["words"]
    return [fold(word if isinstance(word, str) else word[0]).lower() for word in spoken]


def alike(texts, spoken) -> float:
    return SequenceMatcher(None, texts, spoken, autojunk=False).ratio()


def two_languages() -> bytes:
    """The first seconds of the Arabic public recording, a pause, and the English one."""
    sound = io.BytesIO()
    with wave.open(sound, "wb") as mixed:
        for language, seconds in (("ar", 12), ("en", 20)):
            with wave.open(str(SAMPLE / f"{language}.wav")) as one:
                if language == "ar":
                    mixed.setparams(one.getparams())
                mixed.writeframes(one.readframes(seconds * one.getframerate()))
                mixed.writeframes(bytes(2 * one.getframerate()))  # a second of silence
    return sound.getvalue()


def parts_of(site, *names):
    """How many times each part of these files was asked for."""
    pattern = re.compile(rf"/engine-files/({'|'.join(names)})\.\d+\.")
    found = [path for path in site.paths() if pattern.match(path)]
    return {path: found.count(path) for path in found}


# --- Downloads

def test_a_language_is_downloaded_when_it_is_chosen(open_site):
    site = open_site()
    page = visit(site)
    expect(message(page)).to_contain_text("First your browser downloads \u2068العربية\u2069 (34\u00a0MB)")
    wait_until_kept(page)
    page.wait_for_timeout(500)
    assert not [path for path in site.paths() if path.endswith(".gz")], "nothing big without a question"
    assert page.evaluate("crossOriginIsolated")
    shoot(page, "on_device_first")
    site.pause = 0.004
    page.locator("#speak").click()
    expect(page.locator("#download")).to_be_visible()
    expect(page.locator("#speak")).to_have_attribute("aria-disabled", "true")
    write(page, "نص")  # the page can be used meanwhile
    seen = {page.locator("#download-size").inner_text() for _ in range(20) if not page.wait_for_timeout(50)}
    assert len(seen) > 3 and all(re.fullmatch(r"\d+ of 34\u00a0MB", one) for one in seen), seen
    shoot(page, "on_device_downloading")
    page.set_viewport_size(PHONE)
    page.wait_for_timeout(300)
    shoot(page, "on_device_downloading_phone")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1280, "height": 800})
    expect(message(page)).to_have_text("\u2068العربية\u2069 is ready. Press the button and speak.", timeout=60_000)
    expect(page.locator("#download")).to_be_hidden()
    expect(page.locator("#speak")).to_have_attribute("aria-disabled", "false")
    assert not parts_of(site, "en", "ur", "harakat")
    assert set(parts_of(site, "ar", "voice").values()) == {1}

    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    expect(message(page)).to_contain_text("English\u2069 is ready", timeout=60_000)
    assert parts_of(site, "en") and not parts_of(site, "ur") and set(parts_of(site, "voice").values()) == {1}
    assert page.errors == []


def test_cancel_and_go_on(open_site):
    site = open_site()
    page = visit(site)
    site.pause = 0.01
    page.locator("#speak").click()
    while len(parts_of(site, "ar")) < 3:
        page.wait_for_timeout(50)
    page.locator("#stop-download").click()
    expect(message(page)).to_contain_text("was stopped")
    expect(page.locator("#download")).to_be_hidden()
    page.wait_for_timeout(500)
    asked = len(site.asked)
    page.wait_for_timeout(1000)
    assert len(site.asked) == asked, "it still downloads"
    site.pause = 0
    download_arabic(page)
    parts = parts_of(site, "ar")
    assert sum(parts.values()) - len(parts) <= 1, "only the part that was cut off comes twice"


def test_another_language_during_a_download(open_site):
    """The first download stops, and only the one that is wanted now goes on."""
    site = open_site()
    page = visit(site)
    site.pause = 0.01
    page.locator("#speak").click()
    while not parts_of(site, "ar"):
        page.wait_for_timeout(50)
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    while not parts_of(site, "en"):
        page.wait_for_timeout(50)
    count = len(parts_of(site, "ar"))
    site.pause = 0
    expect(message(page)).to_contain_text("English\u2069 is ready", timeout=60_000)
    assert len(parts_of(site, "ar")) == count < 6


def test_a_connection_that_breaks(open_site):
    site = open_site()
    page = visit(site)
    site.replaced[r"/engine-files/ar\.3\."] = None
    page.locator("#speak").click()
    expect(message(page)).to_contain_text("The download did not finish", timeout=20_000)
    expect(page.locator("#download")).to_be_hidden()
    site.replaced = {r"/engine-files/ar\.3\.": b"not this file"}
    page.locator("#speak").click()
    expect(message(page)).to_contain_text(re.compile("damaged|did not finish"), timeout=20_000)
    site.replaced = {}
    download_arabic(page)
    assert max(count for path, count in parts_of(site, "ar").items() if "/ar.3." not in path) == 1


def test_a_browser_with_too_little_room(open_site):
    """It works, says that it will download again, and the room is left for handwritings."""
    site = open_site(**{"dom.quotaManager.temporaryStorage.fixedLimit": 40 * 1024})
    page = visit(site)
    page.locator("#speak").click()
    expect(message(page)).to_contain_text("too little room to keep it", timeout=60_000)
    assert page.evaluate("async () => (await (await caches.open('khatt-engine')).keys()).filter(({ url }) => url.includes('/ar.')).length") == 0
    assert dictate(page, seconds=6) > 0.5
    page.reload()
    expect(message(page)).to_contain_text("First your browser downloads")


@pytest.mark.parametrize("lacks", ["delete window.DecompressionStream", "WebAssembly.validate = () => false"])
def test_a_browser_that_is_too_old(open_site, lacks):
    site = open_site()
    page = visit(site, f"() => {{ {lacks} }}")
    expect(message(page)).to_contain_text("This browser is too old")
    write(page, "ما زلت أكتب")
    assert shown_lines(page) == ["ما زلت أكتب"]
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    expect(message(page)).to_contain_text("This browser is too old")
    assert not [path for path in site.paths() if path.endswith(".gz")]


# --- Later visits

def test_a_later_visit_without_a_connection(open_site):
    site = open_site()
    page = visit(site)
    download_arabic(page)
    wait_until_kept(page)
    page.close()
    asked = len(site.asked)
    site.is_cut = True
    page = visit(site)
    page.wait_for_timeout(1500)
    expect(message(page)).to_have_text("")  # nothing to download, nothing to complain about
    assert dictate(page, seconds=8) > 0.5
    choose_handwriting(page, "Ruqaa")  # fonts are kept too
    assert page.evaluate("async () => { await document.fonts.ready; return [...document.fonts].some((one) => one.status === 'loaded' && /ruqaa/i.test(one.family)) }")
    assert set(site.paths()[asked:]) <= {"/service-worker.js"}, "only the question for a new version"
    assert page.errors == []


def change(web, text):
    file = web / "strings.js"
    file.write_text(re.sub(r'(en: \{\n    title: )"[^"]*"', rf'\1"{text}"', file.read_text("utf-8"), count=1), "utf-8")


def test_a_new_version_takes_the_place_of_the_old_one(open_site, tmp_path):
    web = copy_of_web(tmp_path / "web")
    site = open_site(web=web)
    page = visit(site)
    download_arabic(page)
    wait_until_kept(page)
    write(page, "نصي")
    parts = parts_of(site, "ar", "voice", "engine.*")
    page.wait_for_timeout(700)

    change(web, "Second")
    open_again(page)  # still the old one, which finds the new one
    expect(page).to_have_title("Murmurink")
    until(page, "async () => Boolean((await navigator.serviceWorker.getRegistration()).waiting)")
    other = visit(site)  # with two pages open nobody is moved to other files
    expect(other).to_have_title("Murmurink")
    expect(page).to_have_title("Murmurink")
    other.close()
    open_again(page)
    expect(page).to_have_title("Second")
    expect(page.locator(".typing")).to_be_editable()
    assert shown_lines(page) == ["نصي"]
    assert page.evaluate("async () => (await caches.keys()).filter((name) => name.startsWith('khatt-page-')).length") == 1
    page.wait_for_timeout(1500)
    assert parts_of(site, "ar", "voice", "engine.*") == parts, "models that are the same are not downloaded again"

    # While the server is being updated it gives files of two versions: the browser must not keep such a mix.
    change(web, "Third")
    site.replaced["/static/strings.js"] = b"// of another version"
    open_again(page)
    page.wait_for_timeout(2500)
    open_again(page)
    expect(page).to_have_title("Second")
    site.replaced = {}
    for _ in range(10):  # one visit fetches it, the next one uses it
        open_again(page)
        page.wait_for_timeout(1000)
        if page.title() == "Third":
            break
    expect(page).to_have_title("Third")
    assert page.errors == []


def open_again(page):
    """Reloads the page. For a new version it reloads itself once more, and Playwright calls the first time aborted."""
    try:
        page.reload()
    except Error as error:
        if "NS_BINDING_ABORTED" not in str(error):
            raise
    expect(page.locator(".typing")).to_be_editable()


def until(page, condition):
    for _ in range(100):
        if page.evaluate(condition):
            return
        page.wait_for_timeout(100)
    raise AssertionError(condition)


def test_behind_the_password_of_the_web_server(playwright, open_site, tmp_path):
    """After a restart the browser does not know the password. The page opens all the same, but asks for it: without it the
    browser would never hear of a new version."""
    site = open_site()
    site.password = "Basic " + base64.b64encode(b"tux:three green lamps").decode()
    credentials = {"username": "tux", "password": "three green lamps"}
    asked = 0
    for _ in range(2):
        context = playwright.firefox.launch_persistent_context(str(tmp_path / "profile"), http_credentials=credentials, **way(site))
        page = context.new_page()
        page.goto(site.address)
        expect(page.locator(".typing")).to_be_editable()
        wait_until_kept(page)
        page.wait_for_timeout(1500)
        answered = [one.path for one in site.asked[asked:] if one.status == 200]
        assert answered.count("/service-worker.js") >= 1
        asked = len(site.asked)
        context.close()
    assert set(answered) == {"/service-worker.js"}, "the second visit needs nothing else"


def test_switching_it_off_again(open_site):
    """A server that is started without --on-device gets its visitors back."""
    site = open_site()
    page = visit(site)
    wait_until_kept(page)
    site.server.stop()
    site.server.options, site.server.module = (), STAND_INS
    site.server.start()
    page.reload()
    until(page, "async () => !(await navigator.serviceWorker.getRegistration())")
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    page.wait_for_timeout(300)
    assert "/api/handwritings" in site.paths()
    assert page.evaluate("async () => (await caches.keys()).filter((name) => name.startsWith('khatt-page-')).length") == 0


def test_another_language_while_speaking(open_site):
    """If it must be downloaded first, the recording ends, so that nobody speaks to a page that cannot listen."""
    site = open_site()
    page = visit(site)
    download_arabic(page)
    page.evaluate(PLAY, base64.b64encode((SAMPLE / "ar.wav").read_bytes()).decode())
    page.locator("#speak").click()
    page.locator("#writing .word").nth(2).wait_for(timeout=30_000)
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    expect(message(page)).to_contain_text("English\u2069 is ready", timeout=60_000)
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    assert page.locator("#writing .word").count() >= 3
    page.evaluate(PLAY, base64.b64encode((SAMPLE / "en.wav").read_bytes()).decode())
    page.locator("#speak").click()  # now both are there, so the recording goes on in the other language
    page.wait_for_timeout(3000)
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="العربية").click()
    page.wait_for_timeout(2500)
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=60_000)
    assert page.errors == []


def test_a_recogniser_that_does_not_start(open_site):
    site = open_site()
    site.replaced[r"/static/engine/speech-worker\.js"] = b"throw new Error('broken')"
    page = visit(site)
    page.locator("#speak").click()
    expect(message(page)).to_have_text("Something has stopped working. Reload the page. Your text is kept.", timeout=60_000)
    show_in(page, "ar")
    expect(message(page)).to_contain_text("توقف جزء من البرنامج")


def stand_still(site, seconds):
    """Something else keeps the recogniser's thread busy after its first second of sound."""
    worker = (WEB / "engine" / "speech-worker.js").read_text("utf-8")
    read = "const transcript = recording.feed(samples);"
    assert read in worker
    wait = f"""if ((self.heard = (self.heard ?? 0) + samples.length) > 16000 && !self.stood) {{
      self.stood = true;
      const end = performance.now() + {seconds * 1000};
      while (performance.now() < end);
    }}"""
    site.replaced[r"/static/engine/speech-worker\.js"] = worker.replace(read, f"{read} {wait}").encode()


def test_a_device_that_is_slow_for_a_moment(open_site):
    """The page says so early, takes it back when it has caught up, and loses nothing."""
    site = open_site()
    stand_still(site, 8)
    page = visit(site)
    download_arabic(page)
    page.evaluate("""() => {
      window.said = [];
      const place = document.getElementById("message");
      new MutationObserver(() => said.push(place.textContent)).observe(place, { childList: true, subtree: true, characterData: true });
    }""")
    understood = dictate(page)
    said = [text for text in page.evaluate("said") if text]
    print(f"{understood:.0%} as spoken", said)
    slow = next(place for place, text in enumerate(said) if "This device is slow right now" in text)
    assert any(text.startswith("Listening") for text in said[slow:]), said
    assert not any("could not keep up" in text for text in said)
    assert understood > 0.7


def test_a_device_that_is_too_slow(open_site):
    """The page stops listening, says why, and still writes what was said until then."""
    site = open_site()
    stand_still(site, 33)
    page = visit(site)
    download_arabic(page)
    page.evaluate(PLAY, base64.b64encode((SAMPLE / "ar.wav").read_bytes()).decode())
    page.locator("#speak").click()
    expect(message(page)).to_contain_text("This device is slow right now", timeout=15_000)
    shoot(page, "on_device_slow")
    expect(message(page)).to_contain_text("This device could not keep up", timeout=40_000)
    assert not page.evaluate("window.clipEnded"), "it stopped by itself"
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle", timeout=60_000)
    assert page.locator("#writing .word").count() > 8


# --- Following the speaker

def test_following_the_speaker(open_site):
    """Only into languages that are there: another one is offered with its size, and only then the detector is fetched."""
    site = open_site()
    page = visit(site)
    download_arabic(page)
    assert not parts_of(site, "detector", "en", "ur")
    open_settings(page)
    expect(page.locator(".add-language")).to_have_text([re.compile(r"English.* \(37\sMB\)"), re.compile(r"اردو.* \(36\sMB\)")])
    shoot(page, "on_device_add_language")
    page.locator(".add-language", has_text="English").click()
    expect(message(page)).to_contain_text("English\u2069 is ready. Murmurink now writes it too", timeout=60_000)
    assert parts_of(site, "detector", "en") and not parts_of(site, "ur")
    assert set(parts_of(site, "detector", "en", "ar", "voice").values()) == {1}
    open_settings(page)
    expect(page.locator(".add-language")).to_have_count(1)
    page.keyboard.press("Escape")
    asked = len(site.asked)

    speak(page, two_languages())
    texts = written(page)
    arabic, english = words_of("ar"), words_of("en")
    place = next(place for place, text in enumerate(texts) if re.match("[a-z]", text))
    got = alike(texts[:place], arabic[:place]), alike(texts[place:], english[:len(texts) - place])
    print(f"{got[0]:.0%} of the Arabic and {got[1]:.0%} of the English as spoken")
    assert min(got) > 0.7
    shoot(page, "on_device_two_languages")
    assert set(site.paths()[asked:]) <= {"/service-worker.js", "/engine-files/manifest.json"}

    wait_until_kept(page)
    page.close()
    site.is_cut = True  # and later without a connection, beginning in the other language
    page = visit(site)
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    page.wait_for_timeout(1000)
    page.locator("#clear").click()
    speak(page, two_languages())
    assert sum(bool(re.match("[ء-ي]", text)) for text in written(page)) > 10
    assert page.errors == []


def test_a_language_that_is_not_added_in_the_end(open_site):
    """Neither Cancel nor a broken connection takes anything away: Arabic goes on."""
    site = open_site()
    page = visit(site)
    download_arabic(page)
    site.pause = 0.05
    open_settings(page)
    page.locator(".add-language", has_text="English").click()
    page.locator("#stop-download").click()
    expect(message(page)).to_contain_text("open Settings")
    site.pause = 0
    site.replaced[r"/engine-files/detector\."] = None
    open_settings(page)
    page.locator(".add-language", has_text="English").click()
    expect(page.locator("#message")).to_have_class(re.compile("problem"), timeout=60_000)
    assert dictate(page, seconds=8) > 0.5
    assert page.errors == []


def test_not_following(open_site):
    """Who switches it off gets no detector, also with two languages."""
    site = open_site()
    page = visit(site)
    download_arabic(page)
    open_settings(page)
    page.locator("#speech-choices label:has([name=notice][value=off])").click()
    expect(page.locator(".add-language")).to_have_count(0)
    page.keyboard.press("Escape")
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    expect(message(page)).to_contain_text("English\u2069 is ready", timeout=60_000)
    assert not parts_of(site, "detector")
    open_settings(page)
    page.locator("#speech-choices label:has([name=notice][value=on])").click()  # the user wants it now
    for _ in range(100):
        if parts_of(site, "detector"):
            break
        page.wait_for_timeout(100)
    assert parts_of(site, "detector")


# --- What leaves the browser

def test_nothing_of_the_user_leaves_the_browser(open_site):
    """Everything at once, with the real programs: a photo is learned, speech is written in that hand with harakat, own words
    and a backup are kept. The recorder is the only way out, so it sees every request. Takes a few minutes."""
    site = open_site()
    page = visit(site)
    expect(message(page)).to_contain_text("First your browser downloads")
    download_arabic(page)
    open_settings(page)
    page.locator("#speech-choices label:has([name=harakat][value=on])").click()
    expect(message(page)).to_contain_text("is ready", timeout=60_000)
    page.keyboard.press("Escape")

    add_button(page).click()
    page.locator("#photos").set_input_files(PHOTO)
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#learning-message")).to_contain_text("only this once")
    expect(page.locator("#learning-message")).to_contain_text("a few minutes", timeout=60_000)
    page.wait_for_timeout(2000)
    downloaded = len(site.asked)
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=600_000)
    page.get_by_label("Name").fill("Secret hand")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(message(page)).to_contain_text("Secret hand", timeout=20_000)
    assert page.evaluate("navigator.storage.persisted()"), "the browser was not asked to keep the handwriting"

    alike = dictate(page)
    print(f"{alike:.0%} as spoken")
    assert alike > 0.7
    page.wait_for_timeout(3000)
    shoot(page, "on_device_written")
    words = page.locator("#writing .word")
    assert page.locator("#writing .word img").count() > 0.9 * words.count()
    assert sum(any("\u064b" <= letter <= "\u0652" for letter in text) for text in page.evaluate(
        "[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text)")) > words.count() / 2
    open_settings(page)
    page.locator("#own-words").click()
    page.locator("#new-word").fill("مظفر")
    page.keyboard.press("Enter")
    expect(page.locator("#own-list")).to_contain_text("مظفر")
    page.locator("#words-dialog .close").click()
    page.keyboard.press("Escape")
    open_handwritings(page)
    page.locator("#manage").click()
    with page.expect_download():
        page.get_by_role("button", name="Save a backup").click()

    # While learning and speaking nothing was asked for at all, but perhaps whether there is a new version.
    assert set(site.paths()[downloaded:]) <= {"/service-worker.js"}, site.paths()[downloaded:]
    known = re.compile(r"/$|/static/[\w/.-]+$|/service-worker\.js$|/(engine|learning)-files/[\w.-]+$")
    for one in site.asked:
        assert one.address.startswith(site.address), f"another address: {one.address}"
        assert one.method == "GET" and one.body == b"" and "?" not in one.address, one
        assert known.match(one.path) and one.status in (200, 304), one
        assert not {name.lower() for name in one.headers} & {"cookie", "content-length", "transfer-encoding", "upgrade"}, one.headers
        carried = json.dumps(one.headers)
        assert len(carried) < 1200 and "Secret" not in carried, carried
    assert page.errors == []


# --- A handwriting from the server

@pytest.mark.parametrize("kind", ["made", "learned"])
def test_a_handwriting_moves_from_the_server_to_the_browser(open_site, tmp_path, hand, kind):  # noqa: F811
    """Saved as a file on the website of today, opened on the one without a server: complete, and it draws the same."""
    if kind == "learned":
        hand = from_a_public_page(tmp_path / "learned")
    site = open_site()
    old = Server(tmp_path / "old", STAND_INS, {"KHATT_APP": "real ink"})
    try:
        folder = old.data / "handwritings" / "0123456789ab"
        folder.mkdir(parents=True)
        imitation.load(hand).save(folder)
        (folder / "meta.json").write_text(json.dumps({"name": "خطّي", "created": 1766900000.5, "pages": 3}))
        site.address, new = old.address + "/", site.address  # the recorder passes on what is for this address
        page = visit(site)
        open_handwritings(page)
        page.locator("#manage").click()
        with page.expect_download() as download:
            page.get_by_role("button", name="Save a backup").click()
        file = tmp_path / "hand.murmurink"
        download.value.save_as(file)
        words = [{"text": word, "seed": seed} for word in "ذهبنا إلى البحر محمد سَلَامٌ ٢٠٢٦، المؤمن ضوءٌ".split() for seed in range(4)]
        theirs = page.evaluate(PIXELS, words)
        page.close()
    finally:
        old.stop()

    site.address = new
    page = visit(site)
    page.locator("#backup-file").set_input_files(file)
    expect(message(page)).to_contain_text("خطّي")
    expect(page.locator(OWN)).to_have_count(1)
    expect(page.locator("#hand-name")).to_have_text("خطّي")  # in use at once
    for word, a, b in zip(words, theirs, page.evaluate(PIXELS, words), strict=True):
        assert a["sizes"] == pytest.approx(b["sizes"], abs=1e-6), word
        assert max(abs(x - y) for x, y in zip(a["alpha"], b["alpha"], strict=True)) <= 1, word

    open_handwritings(page)
    page.locator("#manage").click()
    with page.expect_download() as download:
        page.get_by_role("button", name="Save a backup").click()
    again = tmp_path / "again.murmurink"
    download.value.save_as(again)
    with zipfile.ZipFile(file) as before, zipfile.ZipFile(again) as after:
        assert sorted(before.namelist()) == sorted(after.namelist()) == ["ink.npz", "meta.json", "profile.json"]
        for part in ("ink.npz", "profile.json"):
            assert before.read(part) == after.read(part) == (tmp_path / "old/handwritings/0123456789ab" / part).read_bytes()
        assert json.loads(before.read("meta.json")) == json.loads(after.read("meta.json"))


def test_everything_moves_from_the_server_to_the_browser(open_site, tmp_path, hand):  # noqa: F811
    """Handwritings and own words in one file. What is there already is not added again, and own words are joined."""
    site = open_site()
    old = Server(tmp_path / "old", STAND_INS, {"KHATT_APP": "real ink"})
    try:
        for number, name in enumerate(("خطّي", "Second", "Broken")):
            folder = old.data / "handwritings" / f"0123456789a{number}"
            folder.mkdir(parents=True)
            imitation.load(hand).save(folder)
            (folder / "meta.json").write_text(json.dumps({"name": name, "created": 1766900000.5 + number, "pages": 3}))
        (folder / "profile.json").write_text("{}")
        (old.data / "words.json").write_text(json.dumps({"words": [{"text": "مظفر", "heard": ["مضفر"]}, {"text": "Murmurink", "heard": []}]}))
        site.address, new = old.address + "/", site.address
        page = visit(site)
        file = save_everything(page, tmp_path / "server.murmurink")
        page.close()
    finally:
        old.stop()
    with zipfile.ZipFile(file) as parts:
        assert len(parts.namelist()) == 2 + 3 * 3

    site.address = new
    page = visit(site)
    page.evaluate("""async () => (await import("/static/backend.js")).api.keepOwnWords([{ text: "مظفر", heard: ["مظفّر"] }, { text: "نور", heard: [] }])""")
    page.locator("#backup-file").set_input_files(file)
    expect(message(page)).to_have_text(
        "The backup is open. New: handwritings: 2, own words: 2. Handwritings that could not be read: 1.")
    expect(page.locator(OWN)).to_have_count(2)
    expect(page.locator("#hand-name")).to_have_text("Second")
    words = page.evaluate("""async () => (await import("/static/backend.js")).api.ownWords()""")
    assert words == [{"text": "مظفر", "heard": ["مظفّر", "مضفر"]}, {"text": "نور", "heard": []}, {"text": "Murmurink", "heard": []}]
    open_handwritings(page)
    shoot(page, "on_device_save_everything")
    page.keyboard.press("Escape")

    again = save_everything(page, tmp_path / "browser.murmurink")
    page.locator("#backup-file").set_input_files(again)
    expect(message(page)).to_have_text("Everything in this backup is here already.")
    expect(page.locator(OWN)).to_have_count(2)
    with zipfile.ZipFile(file) as before, zipfile.ZipFile(again) as after:
        for name in after.namelist():
            if name.startswith(("1/", "2/")):
                assert name.endswith("meta.json") or before.read(name) == after.read(name)
        assert json.loads(after.read("words.json"))["words"] == words

    for name, content in {"meta.json": b'{"format": "khatt-everything", "version": 2}', "words.json": b"[]"}.items():
        damaged = tmp_path / "damaged.murmurink"
        with zipfile.ZipFile(file) as parts, zipfile.ZipFile(damaged, "w") as copy:
            for one in parts.namelist():
                copy.writestr(one, content if one == name else parts.read(one))
        page.locator("#backup-file").set_input_files(damaged)
        expect(message(page)).to_contain_text("not a")
        page.locator("#backup-file").set_input_files([])
    expect(page.locator(OWN)).to_have_count(2)
    assert page.errors == []


def save_everything(page, file):
    open_handwritings(page)
    with page.expect_download() as download:
        page.locator("#save-everything").click()
    assert re.fullmatch(r"Murmurink \d{4}-\d\d-\d\d\.murmurink", download.value.suggested_filename)
    download.value.save_as(file)
    return file


PIXELS = """async (words) => {
  const { api } = await import("/static/backend.js");
  const [{ id }] = await api.handwritings();
  const inks = await api.draw(id, words);
  return Promise.all(inks.map(async ({ src, ...sizes }) => {
    const image = new Image();
    image.src = src;
    await image.decode();
    const pen = new OffscreenCanvas(image.width, image.height).getContext("2d");
    pen.drawImage(image, 0, 0);
    return { sizes, alpha: [...pen.getImageData(0, 0, image.width, image.height).data].filter((_, i) => i % 4 === 3) };
  }));
}"""


# --- Texts

def test_the_texts():
    code = "import('./web/browser-strings.js').then(({ BROWSER_STRINGS }) => console.log(JSON.stringify(BROWSER_STRINGS)))"
    found = json.loads(subprocess.run(["node", "-e", code], cwd=PROJECT, capture_output=True, check=True, text=True).stdout)
    assert found["en"].keys() == found["ar"].keys()
    for texts in found.values():
        for text in [*texts.values(), *texts["errors"].values()]:
            if isinstance(text, str):
                assert not re.search(r"\bphone|\bthe app\b|install|server|الهاتف|هاتفك|ثبّت", text), text


def test_the_page_in_arabic(open_site):
    site = open_site()
    page = visit(site)
    show_in(page, "ar")
    expect(message(page)).to_contain_text("٣٤")
    shoot(page, "on_device_first_arabic")
    site.pause = 0.01
    page.locator("#speak").click()
    expect(page.locator("#download-size")).to_contain_text("من ٣٤")
    shoot(page, "on_device_downloading_arabic")
    page.locator("#stop-download").click()
    expect(message(page)).to_contain_text("توقف التنزيل")
