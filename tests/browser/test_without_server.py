"""The page without a server, as the Android app shows it: no login, and no request but for its own files."""
import base64
import json
import re
import sys
from pathlib import Path

import pytest
from playwright.sync_api import expect

from browser_tools import OWN, SWITCHES, add_button, choose_handwriting, open_handwritings, open_settings, show_in, wait_until_still
from device_page import NATIVE, DeviceFiles
from murmurink.fixes.expected import expected
from murmurink.handwriting import imitation
from murmurink.server.uploads import decode_page
from scripted_server import shown_lines, write
from test_page import WRITERS, shoot

sys.path.append(str(Path(__file__).resolve().parents[1] / "engine"))
from made_hand import made_hand  # noqa: E402

PHOTO = WRITERS / "modern_1" / "source_1.png"
PHONE = {"width": 375, "height": 720}
# Answers for the app: `saved` keeps what the page wanted to save, `answer` is what the user did.
APP = """() => {
  window.khattNative = { postMessage() {} };
  window.app = { saved: [], answer: "saved" };
  window.khattApp = Object.assign(new EventTarget(), { postMessage(text) {
    const wish = JSON.parse(text);
    app.saved.push(wish);
    const data = JSON.stringify({ type: app.answer, id: wish.id });
    setTimeout(() => khattApp.dispatchEvent(new MessageEvent("message", { data })), 50);
  } });
}"""


@pytest.fixture(scope="module")
def hand(tmp_path_factory):
    """A handwriting made from the base font."""
    folder = tmp_path_factory.mktemp("hand")
    made_hand(7).save(folder)
    return folder


@pytest.fixture
def files(hand):
    files = DeviceFiles({f"/test/{name}": hand / name for name in ("profile.json", "ink.npz")})
    yield files
    files.stop()


@pytest.fixture
def device(firefox, files):
    """Opens the page in the app. Afterwards every request must have been for one of its own files."""
    contexts = []

    def open_page(prepare="() => {}", errors=(), size=PHONE):
        context = firefox.new_context(viewport=size, locale="en-US", accept_downloads=True)
        contexts.append(context)
        page = context.new_page()
        page.set_default_timeout(8000)
        page.asked, page.errors, page.sockets = [], [], []
        page.on("request", lambda request: page.asked.append((request.method, request.url)))
        page.on("websocket", lambda socket: page.sockets.append(socket.url))
        page.on("pageerror", lambda error: page.errors.append(str(error)))
        page.on("console", lambda line: page.errors.append(line.text) if line.type == "error" else None)
        page.add_init_script(f"({SWITCHES})(); ({prepare})(); ({APP})()")
        page.goto(files.address)
        expect(page.locator(".typing")).to_be_editable()
        page.expected_errors = errors
        return page

    open_page.contexts = contexts
    yield open_page
    for context in contexts:
        for page in context.pages:
            check_requests(page, files)
            assert [error for error in page.errors if not any(one in error for one in page.expected_errors)] == []
        context.close()


def check_requests(page, files):
    """Nothing may leave the page: only GET, only its own address, only files that are there, and no connection."""
    assert page.sockets == []
    for method, address in page.asked:
        assert method == "GET", (method, address)
        assert address.startswith((files.address, "data:", f"blob:{files.address}")), address
        assert "/api/" not in address and "/ws/" not in address
    assert files.requests and all(method == "GET" and is_there for method, _, is_there in files.requests), files.requests


def learn(page, name="My pen", photo=PHOTO):
    add_button(page).click()
    page.locator("#photos").set_input_files(photo)
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    page.get_by_label("Name").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.locator("#message")).to_contain_text(name)


def start(page):
    count = page.evaluate("phone.starts.length")
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "listening")
    while page.evaluate("phone.starts.length") == count:
        page.wait_for_timeout(20)


def say(page, *words):
    """Each word is a text, or a text and its language."""
    page.evaluate("(words) => phone.say(words)", [
        {"text": word} if isinstance(word, str) else {"text": word[0], "language": word[1]} for word in words])
    page.wait_for_timeout(100)


def stop(page):
    page.locator("#speak").click()
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")


def test_nothing_of_a_login(device):
    page = device()
    for language in ("en", "ar"):
        if language == "ar":
            show_in(page, language)
        page.locator("#open-more").click()
        expect(page.locator("#open-account")).to_be_hidden()
        page.keyboard.press("Escape")
        for one in ("#account-menu", "#password-dialog", "#leave-dialog", "#people-dialog"):
            expect(page.locator(one)).to_be_hidden()
        shown = page.locator("body").inner_text()
        assert not re.search(r"log ?in|account|password|invit|الحساب|كلمة المرور|دعوة", shown, re.IGNORECASE), shown


def test_from_a_photo_to_words_in_ink(device):
    page = device()
    learn(page)
    assert page.evaluate("phone.learned") == [[PHOTO.stat().st_size, ""]]
    start(page)
    assert page.evaluate("phone.loaded") == ["ar"]  # it was ready before
    assert page.evaluate("phone.starts[0].expected") == expected("ar", [])  # as the server tells its recogniser
    say(page, "ذهبنا", "إلى", "البحر")
    expect(page.locator("#writing .word img")).to_have_count(3)
    assert page.evaluate("phone.bytes") > 0
    stop(page)
    expect(page.locator("#message")).to_contain_text("Tap a word")
    page.reload()  # as when the app is opened again
    expect(page.locator("#writing .word img")).to_have_count(3)
    assert shown_lines(page) == ["ذهبنا إلى البحر"]
    expect(page.locator("#hand-name")).to_have_text("My pen")


def test_cancel_and_bad_photos(device):
    page = device("() => {}")
    page.evaluate("phone.learn.seconds = 20")
    add_button(page).click()
    page.locator("#photos").set_input_files(PHOTO)
    learn_button = page.get_by_role("button", name="Learn my handwriting")
    learn_button.click()
    expect(page.locator("#learning-message")).to_contain_text("few minutes")
    shoot(page, "device_learning")
    page.get_by_role("button", name="Cancel").click()
    expect(learn_button).to_be_visible()
    assert page.evaluate("phone.wasStopped")

    page.evaluate("phone.learn = { seconds: 0.05, problem: 'blank_page', page: 1 }")
    learn_button.click()
    problem = page.locator("#add-dialog .problem")
    expect(problem).to_contain_text("Page 1: No handwriting was found")
    page.evaluate("phone.learn = { seconds: 0.05, problem: 'heic_picture', page: 1 }")
    learn_button.click()
    expect(problem).to_contain_text("HEIC")
    page.evaluate("phone.learn = { seconds: 0.05 }")
    learn_button.click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    page.keyboard.press("Escape")  # dropped, not saved
    expect(page.locator(OWN)).to_have_count(0)


def test_rename_and_delete(device):
    page = device()
    learn(page)
    open_handwritings(page)
    page.locator("#manage").click()
    page.get_by_role("button", name="Rename: My pen").click()
    page.keyboard.type("Blue pen")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Delete: Blue pen").click()
    page.get_by_role("button", name="Delete", exact=True).click()
    expect(page.locator("#saved")).to_contain_text("No handwriting is saved yet")
    expect(page.locator(OWN)).to_have_count(0)


def test_a_backup_out_and_in(device, tmp_path, hand):
    page = device()
    learn(page, "Pen: أ/ب")
    open_handwritings(page)
    page.locator("#manage").click()
    save = page.locator("#saved button", has_text="Save a backup")
    for answer, shown in (("cancelled", "Save a backup"), ("saved", "Backup saved")):
        page.evaluate("(answer) => { app.answer = answer }", answer)
        save.click()
        page.wait_for_timeout(300)
        expect(page.locator("#saved button").nth(1)).to_have_text(shown)
    shoot(page, "device_backup")
    page.evaluate("app.answer = 'failed'")
    page.locator("#saved button", has_text="Backup saved").click()
    expect(page.locator("#manage-dialog .problem")).to_contain_text("could not be saved")
    saved = page.evaluate("app.saved")
    assert [(one["type"], one["name"]) for one in saved] == [("save", "Pen أ ب.murmurink")] * 3
    backup = tmp_path / "any name.bin"  # a phone may change the name
    backup.write_bytes(base64.b64decode(saved[1]["data"]))
    page.locator("#manage-dialog .close").click()

    other = device(errors=["not a handwriting"])
    open_handwritings(other)
    expect(other.locator("#open-backup")).to_be_visible()
    with other.expect_file_chooser() as chooser:
        other.locator("#open-backup").click()
    chooser.value.set_files(backup)
    expect(other.locator("#message")).to_contain_text("Pen: أ/ب")
    assert len(other.locator(OWN).all()) == 1
    other.locator("#backup-file").set_input_files(PHOTO)
    expect(other.locator("#message")).to_contain_text("not a backup from Murmurink")
    expect(other.locator(OWN)).to_have_count(1)


def test_a_normal_download_in_a_browser(device, hand):
    page = device("() => {}")
    learn(page)
    page.evaluate("() => { delete window.khattApp }")
    open_handwritings(page)
    page.locator("#manage").click()
    with page.expect_download() as download:
        page.locator("#saved button", has_text="Save a backup").click()
    assert download.value.suggested_filename == "My pen.murmurink"


def test_the_picture_goes_through_the_app(device):
    page = device()
    write(page, "نص قصير")
    page.locator("#open-more").click()
    page.locator("#save-picture").click()
    page.wait_for_timeout(500)
    [saved] = page.evaluate("app.saved")
    assert saved["name"] == "murmurink.png" and base64.b64decode(saved["data"]).startswith(b"\x89PNG")


def test_following_the_speaker(device):
    page = device()
    learn(page)
    start(page)
    began = page.evaluate("phone.starts.at(-1)")
    assert began["notice"] is True and set(began["others"]) == {"en", "ur"} and "Assalamu alaikum" in began["others"]["en"]
    say(page, "ذهبنا", ("Hello", "en"), ("there", "en"), ("the", "en"), ("the", "en"), ("house", "en"))
    assert shown_lines(page)[0] == "ذهبنا" and "Hello there the" in shown_lines(page)[1]
    expect(page.locator("#spoken")).to_have_text("English")
    expect(page.locator("#writing .word img")).to_have_count(1)  # a handwriting has only Arabic letters
    stop(page)
    expect(page.locator("#spoken")).to_have_text("العربية")


def test_an_engine_that_cannot_follow_or_add_harakat(device):
    page = device("() => { window.khattAble = { notice: false, harakat: false } }")
    open_settings(page)
    expect(page.locator("[data-group=fixes]")).to_be_visible()
    expect(page.locator("[data-group=notice], [data-group=harakat]")).to_have_count(0)
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    start(page)
    assert page.evaluate("phone.starts.at(-1).notice") is False


def test_another_language(device):
    page = device()
    page.locator("#speech-settings").click()
    page.locator("#speech-menu label", has_text="English").click()
    page.wait_for_timeout(200)
    assert page.evaluate("phone.loaded") == ["ar", "en"]  # before the button is pressed
    start(page)
    say(page, "Hello", "there")
    assert shown_lines(page) == ["Hello there"]
    stop(page)


def test_harakat_corrections_and_own_words(device):
    page = device()
    open_settings(page)
    page.locator("#speech-choices label:has([name=harakat][value=on])").click()
    page.locator("#own-words").click()
    page.locator("#new-word").fill("مظفر")
    page.keyboard.press("Enter")
    expect(page.locator("#own-list")).to_contain_text("مظفر")
    page.locator("#words-dialog .close").click()
    if page.locator("#more").is_visible():
        page.keyboard.press("Escape")
    start(page)
    assert "مظفر" in page.evaluate("phone.starts.at(-1).expected")
    say(page, "ذهبت", "في", "في", "البيت.")
    expect(page.locator("#offer")).to_contain_text("Removed")  # a word said twice by mistake
    page.wait_for_timeout(300)
    stop(page)
    page.wait_for_timeout(300)
    words = shown_lines(page)[0].split()
    assert len(words) == 3 and all("\u064e" in word for word in words), words


def test_ready_made_styles(device):
    page = device()
    choose_handwriting(page, "Ruqaa")
    expect(page.locator("#sheet")).to_have_attribute("data-ar", "ruqaa")


def test_the_back_button(device):
    page = device()
    assert page.evaluate("khattBack()") is False
    open_settings(page)
    assert page.evaluate("khattBack()") is True
    expect(page.locator("#settings-menu")).to_be_hidden()
    expect(page.locator("#more")).to_be_visible()
    assert page.evaluate("khattBack()") is True
    expect(page.locator("#more")).to_be_hidden()
    add_button(page).click()
    assert page.evaluate("khattBack()") is True
    expect(page.locator("#add-dialog")).to_be_hidden()
    assert page.evaluate("khattBack()") is False


def test_the_microphone_stops_behind_other_apps(device):
    page = device()
    start(page)
    page.evaluate("""() => {
      Object.defineProperty(document, "hidden", { get: () => true, configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
    }""")
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")


def test_storage_that_does_not_work_is_told(device):
    """The page must still open, so that the person can speak."""
    page = device("() => { IDBFactory.prototype.open = () => { throw new DOMException('no', 'SecurityError') } }",
                  errors=["own words could not be read"])  # goes to the log, and the recording goes on without them
    expect(page.locator("#message")).to_contain_text("not allowed to keep")
    start(page)
    say(page, "سلام")
    assert shown_lines(page) == ["سلام"]


def test_a_phone_that_cannot_keep_up(device):
    """The reason is there as soon as nobody listens, and stays when the last words come."""
    page = device()
    start(page)
    say(page, "ذهبنا", "إلى")
    page.evaluate("phone.isSlow = true; phone.recording.answer({ type: 'please_stop', code: 'too_slow' })")
    expect(page.locator("#message")).to_contain_text("could not keep up")
    page.evaluate("phone.recording.answer({ type: 'working' })")
    expect(page.locator("#speak")).to_have_attribute("data-state", "finishing")
    expect(page.locator("#message")).to_contain_text("could not keep up")
    page.evaluate("phone.recording.finish()")
    expect(page.locator("#speak")).to_have_attribute("data-state", "idle")
    expect(page.locator("#message")).to_contain_text("could not keep up")
    assert shown_lines(page) == ["ذهبنا إلى"]


@pytest.mark.parametrize("language", ["en", "ar"])
def test_fingers_and_fields(device, language):
    """Everything can be hit with a finger, nothing is cut off, and no field is so small that a phone enlarges the page."""
    page = device()
    learn(page)
    if language == "ar":
        show_in(page, "ar")
    fields = page.evaluate("""() => [...document.querySelectorAll('input:not([type=radio]):not([type=file]), textarea, select')]
      .map((one) => [one.id || one.className, parseFloat(getComputedStyle(one).fontSize)])""")
    assert fields and all(size >= 16 for _, size in fields), fields
    small = """(place) => [...document.querySelectorAll(`${place} :is(button, .button, summary, select, textarea, .row, label > span)`)]
      .filter((one) => one.checkVisibility() && !one.closest('.unseen')).map((one) => [one, one.getBoundingClientRect()])
      .filter(([, box]) => box.width && (box.height < 44 || box.width < 44 || box.left < 0 || box.right > innerWidth))
      .map(([one, box]) => [one.textContent.trim(), Math.round(box.width), Math.round(box.height)])"""

    def check(place, picture):
        wait_until_still(page)
        shoot(page, f"device_{picture}_{language}")
        assert page.evaluate(small, place) == [], place
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    open_handwritings(page)
    check("#hand-menu", "hands")
    page.locator("#manage").click()
    check("#manage-dialog", "manage")
    page.locator("#manage-dialog .close").click()
    open_settings(page)
    check("#settings-menu", "settings")
    page.locator("#own-words").click()
    check("#words-dialog", "words")
    page.locator("#words-dialog .close").click()
    while page.evaluate("khattBack()"):
        pass
    add_button(page).click()
    page.locator("#photos").set_input_files(PHOTO)
    page.locator("#choice-0").select_option("own")
    check("#add-dialog", "add")


def test_the_keyboard(device):
    """Android makes the page smaller for it. The field in use must stay in view."""
    page = device()
    open_settings(page)
    page.locator("#own-words").click()
    page.locator("#new-word").focus()
    page.set_viewport_size({"width": 375, "height": 380})
    page.wait_for_timeout(200)
    box = page.locator("#new-word").bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= 380


# --- Texts

def strings():
    """The texts for the device, read as JavaScript does."""
    import subprocess
    code = "import('./web/device-strings.js').then(({ DEVICE_STRINGS }) => console.log(JSON.stringify(DEVICE_STRINGS)))"
    return json.loads(subprocess.run(["node", "-e", code], cwd=WRITERS.parents[1], capture_output=True, check=True, text=True).stdout)


def test_every_problem_has_a_text():
    """English texts of the server come with its answer. Here nobody sends them."""
    found = strings()
    project = WRITERS.parents[1]
    codes = set()
    for folder in ("web/engine/store", "web/engine/device", "web/engine/learning", "web"):
        for file in (project / folder).glob("*.js"):
            if file.name not in ("login.js", "account-menu.js", "test.js"):
                codes |= set(re.findall(r'(?:new Problem|problem|FileProblem|refuse|stopAt)\(\s*"([a-z_]+)"', file.read_text("utf-8")))
    codes |= {"storage_full", "storage_refused", "storage_old", "save_failed", "too_slow", "speech_failed", "speech_stuck"}
    page = (project / "web/strings.js").read_text("utf-8")
    english, arabic = page.split("\n  ar: {")
    for code in sorted(codes):
        assert code in found["en"]["errors"] or f"{code}:" in english, code
        assert code in found["ar"]["errors"] or f"{code}:" in arabic, code
    shared = {"save_failed"}  # its English and Arabic are in strings.js
    assert set(found["ur"]["errors"]) - shared <= set(found["ar"]["errors"]) <= set(found["en"]["errors"])
    new = {code for code in found["en"]["errors"] if code not in (project / "murmurink/server/problems.py").read_text() + page}
    assert new | {"storage_failed"} <= set(found["ur"]["errors"])


# --- The website

def test_the_website_loads_nothing_for_the_device(page, server):
    """It asks the server as before, and none of the files for the device is even fetched."""
    asked = []
    page.on("request", lambda request: asked.append(request.url.removeprefix(server.address)))
    page.reload()
    expect(page.locator(".typing")).to_be_editable()
    page.wait_for_timeout(500)
    assert not [one for one in asked if "/engine" in one or "device" in one or "learning-files" in one], asked
    assert {"/api/handwritings", "/api/abilities"} <= set(asked)
    open_handwritings(page)
    expect(page.locator("#open-backup")).to_be_hidden()
    assert page.evaluate("[document.documentElement.dataset.device, window.khattBack].every((one) => one === undefined)")


def from_a_public_page(folder):
    """A handwriting that the server's own program learned from a page of the public test pages."""
    folder.mkdir()
    imitation.learn([decode_page(PHOTO.read_bytes(), 1)], [""], lambda _: None).save(folder)
    return folder


@pytest.mark.environment(KHATT_APP="real ink")
@pytest.mark.parametrize("kind", ["made", "learned"])
def test_a_file_of_the_server_opens_on_the_device_and_draws_the_same(page, server, device, hand, tmp_path, kind):
    """The way for a handwriting that already exists into the app."""
    if kind == "learned":
        hand = from_a_public_page(tmp_path / "learned")
    one = server.data / "handwritings" / "0123456789ab"
    one.mkdir(parents=True)
    imitation.load(hand).save(one)
    (one / "meta.json").write_text(json.dumps({"name": "Made hand", "created": 5, "texts": ["x", "y"]}))
    (one / "page_1.png").write_bytes(b"an old photo")
    page.reload()
    open_handwritings(page)
    page.locator("#manage").click()
    with page.expect_download() as download:
        page.get_by_role("button", name="Save a backup").click()
    assert download.value.suggested_filename == "Made hand.murmurink"
    file = tmp_path / "hand.murmurink"
    download.value.save_as(file)
    assert b"photo" not in file.read_bytes() and b"page_1" not in file.read_bytes()

    phone = device()
    phone.locator("#backup-file").set_input_files(file)
    expect(phone.locator("#message")).to_contain_text("Made hand")
    words = [{"text": word, "seed": seed} for word in "ذهبنا إلى البحر محمد سَلَامٌ ٢٠٢٦، المؤمن".split() for seed in range(3)]
    pixels = """async ([words, isDevice]) => {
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
    theirs, mine = page.evaluate(pixels, [words, False]), phone.evaluate(pixels, [words, True])
    for word, a, b in zip(words, theirs, mine, strict=True):
        assert a["sizes"] == pytest.approx(b["sizes"], abs=1e-6), word
        assert max(abs(x - y) for x, y in zip(a["alpha"], b["alpha"], strict=True)) <= 1, word


def test_each_save_hears_its_own_answer(page):
    """After a second tap the app refuses the second save at once, while the first still waits for the user."""
    answers = page.evaluate("""async () => {
      const { saveFile } = await import("/static/save-file.js");
      const wishes = [];
      window.khattApp = Object.assign(new EventTarget(), { postMessage: (text) => wishes.push(JSON.parse(text)) });
      const saves = [saveFile(new Blob(["a"]), "a.png"), saveFile(new Blob(["b"]), "b.png")];
      while (wishes.length < 2) await new Promise((resolve) => setTimeout(resolve, 5));
      const answer = (id, type) => khattApp.dispatchEvent(new MessageEvent("message", { data: JSON.stringify({ id, type }) }));
      answer(wishes[1].id, "cancelled");
      answer(wishes[0].id, "saved");
      return Promise.all(saves);
    }""")
    assert sorted(answers) == [False, True]
