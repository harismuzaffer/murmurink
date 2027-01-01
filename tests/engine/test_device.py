"""Murmurink without a server, in a real Firefox: storage, backup files, drawing and whole recordings (web/engine/device/)."""
import asyncio
import base64
import io
import json
import os
import random
import zipfile
from pathlib import Path

import numpy as np
import pytest
from aiohttp import web

from murmurink.handwriting import imitation
from made_hand import made_english_hand, made_hand
from page_server import BUILT, PageServer
from test_ink import by_python, made_up_words, picture

os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(__file__).resolve().parents[1] / "browser" / ".browsers")
from playwright.async_api import async_playwright  # noqa: E402  (reads the path above)

MINUTE = 60_000
# Puts on the page what the tests need: `khatt`, and `attempt`, which gives a result or the code of a problem.
PREPARE = """async () => {
    const { DeviceMurmurink } = await import("/static/engine/device/murmurink.js");
    window.DeviceMurmurink = DeviceMurmurink;
    window.parts = { ...(await import("/static/engine/browser-parts.js")) };
    window.attempt = (work) => Promise.resolve().then(work).catch((error) => ({ problem: error.code ?? `no code: ${error.message}`, message: error.message }));
    window.bytes = (text) => Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
    window.text = async (blob) => btoa(Array.from(new Uint8Array(await blob.arrayBuffer()), (byte) => String.fromCharCode(byte)).join(""));
    window.khatt = await DeviceMurmurink.open({ parts });
}"""
ADD = """({ profile, ink, name = "My hand" }) => attempt(() =>
    khatt.addHandwriting({ name, pages: 2, profile: bytes(profile), ink: bytes(ink) }))"""
IMPORT = "(file) => attempt(async () => (await khatt.importBackup(new Blob([bytes(file)]))).handwritings[0])"
OPEN = "(file) => attempt(() => khatt.importBackup(new Blob([bytes(file)])))"


class DeviceServer(PageServer):
    """Also gives an empty page, and allows pictures in the page as murmurink/server/app.py does."""

    async def start(self, port: int = 0) -> str:
        self.replaced["/static/empty.html"] = ""
        return (await super().start(port)).replace("browser-test", "empty")

    @web.middleware
    async def replace(self, request, handler):
        if request.path == "/static/empty.html":
            return web.Response(text="<!DOCTYPE html><title>Test</title>", content_type="text/html")
        return await super().replace(request, handler)

    async def add_headers(self, request, response) -> None:
        await super().add_headers(request, response)
        response.headers["Content-Security-Policy"] += "; img-src 'self' blob: data:"


@pytest.fixture
async def server():
    server = DeviceServer()
    server.address = await server.start()
    yield server
    await server.stop()


@pytest.fixture
async def browser(request):
    # Firefox asks the user whether to keep the data. This answers the question, with yes unless a test says otherwise.
    answer = {"dom.storageManager.prompt.testing": True, "dom.storageManager.prompt.testing.allow": True}
    prefs = answer | getattr(request, "param", {})
    async with async_playwright() as playwright:
        browser = await playwright.firefox.launch(firefox_user_prefs=prefs)
        yield browser
        await browser.close()


@pytest.fixture
async def page(browser, server):
    context = await browser.new_context()  # so that a test can open a second tab
    page = await context.new_page()
    page.set_default_timeout(MINUTE)
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("console", lambda message: print("console:", message.text))
    await page.goto(server.address)
    await page.evaluate(PREPARE)
    yield page
    assert problems == []


@pytest.fixture(scope="module")
def saved_hand(tmp_path_factory) -> Path:
    folder = tmp_path_factory.mktemp("hand")
    made_hand(7).save(folder)
    return folder


def as_text(data: bytes) -> str:
    return base64.b64encode(data).decode()


def files(folder: Path) -> dict:
    return {"profile": as_text((folder / "profile.json").read_bytes()), "ink": as_text((folder / "ink.npz").read_bytes())}


def check_ink(got: dict, ink, line_height: float) -> None:
    """Compare what the page gets with the picture of the server."""
    assert (got["width"], got["height"], got["line_height"]) == (ink.width, ink.height, pytest.approx(line_height))
    assert (got["baseline"], got["advance"]) == pytest.approx((ink.baseline, ink.advance), abs=1e-6)
    kind, data = got["src"].split(",")
    assert kind == "data:image/png;base64"
    mine, theirs = picture(base64.b64decode(data)), picture(ink.png)
    assert np.abs(mine.astype(int) - theirs).max() <= 1


async def test_an_urdu_handwriting_says_so_and_writes_urdu(page, tmp_path):
    made_hand(3, "ur").save(tmp_path)
    added = await page.evaluate(ADD, files(tmp_path))
    assert added["language"] == "ur"
    inks = await page.evaluate("(id) => khatt.api.draw(id, ['گھر', 'ٹوپی', 'Murmurink'].map((text) => ({ text, seed: 1 })))", added["id"])
    assert [ink is None for ink in inks] == [False, False, True]


async def test_an_english_handwriting_writes_english_and_comes_back_from_a_backup(page, tmp_path):
    made_english_hand(8).save(tmp_path)
    added = await page.evaluate(ADD, files(tmp_path))
    assert added["language"] == "en"
    hand, words = imitation.load(tmp_path), ["the", "Queen", "don’t", "£5,"]
    draw = "([id, words]) => khatt.api.draw(id, words.map((text) => ({ text, seed: 1 })))"
    for word, got in zip(words, await page.evaluate(draw, [added["id"], words]), strict=True):
        check_ink(got, hand.draw_word(word, 1), hand.line_height)
    assert await page.evaluate(draw, [added["id"], ["محمد", "😀"]]) == [None, None]

    file = await page.evaluate("async (id) => text((await khatt.exportHandwriting(id)).file)", added["id"])
    unpacked = tmp_path / "backup"
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(file))) as archive:
        archive.extractall(unpacked)  # our own file
    assert json.loads((unpacked / "meta.json").read_text())["language"] == "en"
    assert imitation.load(unpacked).draw_word("the", 2) == hand.draw_word("the", 2)
    back = await page.evaluate(IMPORT, file)
    assert back["id"] != added["id"] and back | {"id": 0} == added | {"id": 0}

    profile, ink = json.loads((tmp_path / "profile.json").read_text()), (tmp_path / "ink.npz").read_bytes()
    first, *others = profile["samples"]
    meta = json.dumps({"format": "khatt-handwriting", "version": 1, "name": "x", "created": 5, "pages": 1, "language": "en"})
    for changes in ({"version": 2}, {"x_height": 0}, {"slant": "0.3"}, {"joined": 2}, {"repairs": {"the": [len(others) + 1]}},
                    {"repairs": {"the": {"samples": [], "letters": []}}}, {"samples": [first | {"letters": ""}, *others]},
                    {"samples": [first | {"letters": [["a", False, False]]}, *others]}, {"language": "xx"}):
        spoiled = zipped({"meta.json": meta, "profile.json": json.dumps(profile | changes), "ink.npz": ink})
        assert (await page.evaluate(IMPORT, as_text(spoiled))).get("problem") == "bad_backup", changes


async def test_a_handwriting_from_saving_to_removing(page, saved_hand):
    added = await page.evaluate(ADD, files(saved_hand))
    assert (added["name"], added["pages"], len(added["id"])) == ("My hand", 2, 12)
    hand = imitation.load(saved_hand)
    words = [{"text": word, "seed": 1} for word in [*made_up_words(random.Random(1), 60), "Murmurink", "", "😀", "ا" * 61]]
    inks = await page.evaluate("([id, words]) => khatt.api.draw(id, words)", [added["id"], words])
    for word, got in zip(words, inks, strict=True):
        ink = by_python(hand, word["text"], 1)
        assert (got is None) == (ink is None), word
        if ink:
            check_ink(got, ink, hand.line_height)
    # The page can show such a picture.
    assert await page.evaluate("""async (src) => {
        const image = new Image(); image.src = src; await image.decode(); return image.naturalWidth; }""", inks[0]["src"]) == inks[0]["width"]
    # A new visit finds it again.
    await page.reload()
    await page.evaluate(PREPARE)
    assert await page.evaluate("khatt.api.handwritings()") == [added]
    renamed = await page.evaluate("(id) => khatt.api.rename(id, '  خطّي \\n الجديد ')", added["id"])
    assert renamed == added | {"name": "خطّي الجديد"}
    for name in ("", "  ", "a" * 41, None):
        assert (await page.evaluate("([id, name]) => attempt(() => khatt.api.rename(id, name))", [added["id"], name]))["problem"] == "bad_name"
    assert await page.evaluate("(id) => khatt.api.remove(id)", added["id"]) is None
    assert await page.evaluate("khatt.api.handwritings()") == []
    for work in ("draw(id, [{ text: 'بيت', seed: 0 }])", "rename(id, 'x')", "remove(id)"):
        assert (await page.evaluate(f"(id) => attempt(() => khatt.api.{work})", added["id"]))["problem"] == "not_found"


async def test_own_words_and_settings(page):
    assert await page.evaluate("khatt.api.ownWords()") == []
    kept = await page.evaluate("khatt.api.keepOwnWords([{ text: ' Murmurink  app ' }])")
    assert kept == [{"text": "Murmurink app", "heard": []}]
    assert (await page.evaluate("attempt(() => khatt.api.keepOwnWords([{ text: '' }]))"))["problem"] == "bad_own_words"
    await page.evaluate("khatt.saved.keepSetting('style', { size: 3 })")
    await page.reload()
    await page.evaluate(PREPARE)
    assert await page.evaluate("khatt.api.ownWords()") == kept
    assert await page.evaluate("khatt.saved.setting('style')") == {"size": 3}
    await page.evaluate("khatt.saved.keepSetting('style', undefined)")
    assert await page.evaluate("khatt.saved.setting('style')") is None
    assert await page.evaluate("khatt.keepSafe()") is True
    assert (await page.evaluate("khatt.storageRoom()"))["room"] > 0


@pytest.mark.parametrize("browser", [{"dom.storageManager.prompt.testing.allow": False}], indirect=True)
async def test_the_user_refuses_to_keep_the_data(page):
    assert await page.evaluate("khatt.keepSafe()") is False
    assert len(await page.evaluate("khatt.api.keepOwnWords([{ text: 'Murmurink' }])")) == 1  # it is still saved


async def test_a_backup_goes_to_the_server_and_back(page, saved_hand, tmp_path):
    added = await page.evaluate(ADD, files(saved_hand) | {"name": "a/b: خطّ"})
    name, file = await page.evaluate("async (id) => { const { file, name } = await khatt.exportHandwriting(id); return [name, await text(file)]; }", added["id"])
    assert name == "a b خطّ.murmurink"
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(file))) as archive:
        assert archive.testzip() is None
        assert sorted(archive.namelist()) == ["ink.npz", "meta.json", "profile.json"]
        archive.extractall(tmp_path)  # our own file
    assert json.loads((tmp_path / "meta.json").read_text())["name"] == "a/b: خطّ"
    assert imitation.load(tmp_path).draw_word("سَلَامٌ", 2) == imitation.load(saved_hand).draw_word("سَلَامٌ", 2)
    back = await page.evaluate(IMPORT, file)
    assert back["id"] != added["id"] and back | {"id": 0} == added | {"id": 0}
    draw = "async (id) => (await khatt.api.draw(id, [{ text: 'سَلَامٌ', seed: 2 }]))[0].src"
    assert await page.evaluate(draw, back["id"]) == await page.evaluate(draw, added["id"])


def zipped(parts: dict, method=zipfile.ZIP_DEFLATED) -> bytes:
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", method) as archive:
        for name, content in parts.items():
            archive.writestr(name, content)
    return file.getvalue()


def spoiled_backups(folder: Path) -> dict[str, bytes]:
    """Backup files that must be refused."""
    profile = json.loads((folder / "profile.json").read_text())
    meta = {"format": "khatt-handwriting", "version": 1, "name": "x", "created": 5, "pages": 1}
    parts = {"meta.json": json.dumps(meta), "profile.json": json.dumps(profile), "ink.npz": (folder / "ink.npz").read_bytes()}

    def with_profile(**changes):
        return zipped(parts | {"profile.json": json.dumps(profile | changes)})

    def with_sample(**changes):
        own = next(i for i, sample in enumerate(profile["samples"]) if not sample["from_font"])
        samples = [sample | changes if i == own else sample for i, sample in enumerate(profile["samples"])]
        return with_profile(samples=samples)

    def with_ink(content: bytes):
        with np.load(folder / "ink.npz") as inks:
            first = inks.files[0]
        with zipfile.ZipFile(folder / "ink.npz") as archive:
            pictures = {name: archive.read(name) for name in archive.namelist()}
        return zipped(parts | {"ink.npz": zipped(pictures | {f"{first}.npy": content})})

    def npy(array) -> bytes:
        file = io.BytesIO()
        np.save(file, array)
        return file.getvalue()
    good = zipped(parts)
    middle = bytearray(good)
    middle[len(good) // 2] ^= 255
    bomb = bytearray(zipped(parts | {"ink.npz": b"\0" * 200_000_000}))
    lying = bytearray(bomb)
    place = lying.rfind(b"PK\x01\x02")
    lying[place + 24:place + 28] = (1000).to_bytes(4, "little")  # says that it is small
    return {
        "empty": b"", "no zip": b"hello" * 100, "cut off": good[:-3000], "one byte": bytes(middle),
        "bomb": bytes(bomb), "lying bomb": bytes(lying),
        "no meta": zipped({name: parts[name] for name in ("profile.json", "ink.npz")}),
        "one part more": zipped(parts | {"evil.html": "<script>"}),
        "other format": zipped(parts | {"meta.json": json.dumps(meta | {"format": "x"})}),
        "newer version": zipped(parts | {"meta.json": json.dumps(meta | {"version": 2})}),
        "no name": zipped(parts | {"meta.json": json.dumps(meta | {"name": " "})}),
        "wrong pages": zipped(parts | {"meta.json": json.dumps(meta | {"pages": "1"})}),
        "from the future": zipped(parts | {"meta.json": json.dumps(meta | {"created": 1e12})}),
        "list as profile": zipped(parts | {"profile.json": "[]"}), "no json": zipped(parts | {"profile.json": "{"}),
        "old profile": with_profile(version=1), "no stroke": with_profile(stroke=None), "stroke 0": with_profile(stroke=0),
        "huge size": with_profile(font_size=[1e9, 1e9]), "gaps": with_profile(gaps={"letter": ["x"], "word": []}),
        "too many samples": with_profile(samples=profile["samples"] * 200), "no samples": with_profile(samples=None),
        "repair of nothing": with_profile(repairs={"محمد": {"samples": [10 ** 6], "letters": []}}),
        "wide joint": with_sample(entry=[-500, 9000]), "letters": with_sample(letters=[["abc", True, True]]),
        "pad": with_sample(right_pad=5000), "half a pad": with_sample(left_pad=0.5), "infinite base": with_sample(base=1e300),
        "other numbers": with_ink(npy(np.zeros((5, 5)))), "huge picture": with_ink(npy(np.zeros((5, 5), np.uint8)).replace(b"(5, 5)", b"(99999, 99999)"[:6])),
        "long picture": with_ink(npy(np.zeros((1, 3000), np.uint8))), "code": with_ink(b"\x80\x04cos\nsystem\n"),
    }


async def test_damaged_and_hostile_backups_are_refused(page, saved_hand):
    for name, content in spoiled_backups(saved_hand).items():
        got = await page.evaluate(IMPORT, as_text(content))
        assert got.get("problem") == "bad_backup", (name, got)
    big = await page.evaluate("attempt(() => khatt.importBackup(new Blob([new Uint8Array(210_000_000)])))")
    assert big["problem"] == "backup_too_big"
    assert await page.evaluate("khatt.api.handwritings()") == []
    # The worker still works after all this.
    assert "id" in await page.evaluate(ADD, files(saved_hand))


async def test_a_backup_of_everything(page, saved_hand):
    """Goes out and in again. Damaged and hostile files change nothing; one unreadable handwriting does not stop the rest."""
    for number in range(2):
        await page.evaluate(ADD, files(saved_hand) | {"name": f"Hand {number}"})
    own = [{"text": "مظفر", "heard": ["مضفر"]}, {"text": "Murmurink", "heard": []}]
    await page.evaluate("(words) => khatt.api.keepOwnWords(words)", own)
    good = base64.b64decode(await page.evaluate("async () => text(await khatt.api.backupAll())"))
    with zipfile.ZipFile(io.BytesIO(good)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    assert len(parts) == 8
    again = await page.evaluate(OPEN, as_text(good))
    assert again == {"handwritings": [], "words": 0, "bad": 0, "isEverything": True}

    many = [{"text": f"word {number}", "heard": []} for number in range(499)]
    everything = {"format": "khatt-everything", "version": 1}
    spoiled = {
        "cut off": good[:-3000], "newer": zipped(parts | {"meta.json": json.dumps(everything | {"version": 2})}),
        "no words": zipped({name: content for name, content in parts.items() if name != "words.json"}),
        "wrong words": zipped(parts | {"words.json": '{"words": [{"text": 5}]}'}), "words as list": zipped(parts | {"words.json": "[]"}),
        "a part missing": zipped({name: content for name, content in parts.items() if name != "2/ink.npz"}),
        "one part more": zipped(parts | {"evil.html": "<script>"}), "other folder": zipped(parts | {"9/meta.json": parts["2/meta.json"]}),
        "bomb": zipped(parts | {"2/ink.npz": b"\0" * 100_000_000}),
        "bad name": zipped(parts | {"2/meta.json": json.dumps(json.loads(parts["2/meta.json"]) | {"name": " "})}),
    }
    for name, content in spoiled.items():
        got = await page.evaluate(OPEN, as_text(content))
        assert got.get("problem") == "bad_backup", (name, got)
    # Too many words together: the user is told, and nothing of the file is kept by halves.
    other = parts | {"words.json": json.dumps({"words": many}), "1/meta.json": json.dumps(json.loads(parts["1/meta.json"]) | {"created": 5})}
    assert (await page.evaluate(OPEN, as_text(zipped(other))))["problem"] == "bad_own_words"
    assert len(await page.evaluate("khatt.api.handwritings()")) == 2
    assert await page.evaluate("khatt.api.ownWords()") == own

    for one in await page.evaluate("khatt.api.handwritings()"):
        await page.evaluate("(id) => khatt.api.remove(id)", one["id"])
    await page.evaluate("khatt.api.keepOwnWords([{ text: 'مظفر', heard: ['a', 'مضفر'] }])")
    got = await page.evaluate(OPEN, as_text(zipped(parts | {"1/profile.json": "{}"})))
    assert ([one["name"] for one in got["handwritings"]], got["words"], got["bad"]) == (["Hand 1"], 1, 1)
    assert await page.evaluate("khatt.api.ownWords()") == [{"text": "مظفر", "heard": ["a", "مضفر"]}, own[1]]


async def test_a_damaged_saved_handwriting_is_told(page, saved_hand):
    """The browser's own copy may be damaged too. Dictation must go on without ink, and other handwritings must work."""
    good = await page.evaluate(ADD, files(saved_hand))
    bad = await page.evaluate("khatt.saved.add({ name: 'x', pages: 1, profile: new Uint8Array(9), ink: new Uint8Array(9) })")
    draw = "(id) => attempt(() => khatt.api.draw(id, [{ text: 'بيت', seed: 0 }]))"
    assert (await page.evaluate(draw, bad["id"]))["problem"] == "unreadable_handwriting"
    assert (await page.evaluate(draw, good["id"]))[0]["width"] > 5


@pytest.mark.parametrize("browser", [{"dom.quotaManager.temporaryStorage.fixedLimit": 2048}], indirect=True)
async def test_full_storage(page, saved_hand):
    """The browser gives 2 MB: the first handwritings fit, then the user is told, and what is there stays."""
    added = []
    while len(added) < 40:
        got = await page.evaluate(ADD, files(saved_hand))
        if "problem" in got:
            break
        added.append(got)
    assert got["problem"] == "storage_full", got
    assert "room" in got["message"]
    kept = await page.evaluate("khatt.api.handwritings()")
    assert sorted(one["id"] for one in kept) == sorted(one["id"] for one in added)
    assert (await page.evaluate("(id) => khatt.api.draw(id, [{ text: 'بيت', seed: 0 }])", added[0]["id"]))[0]["width"] > 5


async def test_storage_that_is_refused(page):
    codes = await page.evaluate("""async () => {
        const real = IDBFactory.prototype.open;
        const codes = [];
        for (const name of ["SecurityError", "InvalidStateError", "UnknownError"]) {
            IDBFactory.prototype.open = () => { throw new DOMException("no", name); };
            codes.push((await attempt(() => DeviceMurmurink.open({ parts, database: "other" }))).problem);
        }
        IDBFactory.prototype.open = real;
        return codes;
    }""")
    assert codes == ["storage_refused", "storage_refused", "storage_failed"]


async def test_two_tabs(server, page, saved_hand):
    """What one tab removes, the other can no longer use; and neither blocks the other."""
    added = await page.evaluate(ADD, files(saved_hand))
    other = await page.context.new_page()
    await other.goto(server.address)
    await other.evaluate(PREPARE)
    assert await other.evaluate("khatt.api.handwritings()") == [added]
    await other.evaluate("(id) => khatt.api.remove(id)", added["id"])
    assert (await page.evaluate("(id) => attempt(() => khatt.api.rename(id, 'x'))", added["id"]))["problem"] == "not_found"


async def test_a_preview_before_saving(page, saved_hand):
    got = await page.evaluate("""async ({ profile, ink }) => {
        await khatt.inker.open("preview", { profile: bytes(profile), ink: bytes(ink) });
        const drawn = await khatt.inker.draw("preview", "بيت", 0);
        await khatt.inker.forget("preview");
        return [drawn, await attempt(() => khatt.inker.draw("preview", "بيت", 0))];
    }""", files(saved_hand))
    check_ink(got[0], imitation.load(saved_hand).draw_word("بيت", 0), imitation.load(saved_hand).line_height)
    assert got[1]["problem"] == "not_found"


# --- Recordings

# Plays the part of the speech worker: `say` gives a transcript as speech-worker.js would.
PRETEND = """() => {
    const { BrowserEngine } = window.engines;
    class Pretender extends EventTarget {
        set onmessage(call) { this.call ??= (this.addEventListener("message", (event) => this.take(event)), true); this.take = call; }
        postMessage(order) { this.orders.push(order); if (order.type === "start") this.id = order.id; }
        terminate() {}
    }
    window.speech = Object.assign(new Pretender(), { orders: [] });
    window.say = (settled, newest = [], type = "heard") => {
        const times = settled.map((_, i) => [i / 2, i / 2 + 0.4]);
        speech.dispatchEvent(new MessageEvent("message", { data: { type, id: speech.id, seconds: 1, ms: 1, transcript: { settled, newest, times } } }));
    };
    khatt.useLanguage = async (language) => Object.assign(new BrowserEngine(), { language, languages: [language], speech });
}"""
RECORD = """(start) => {
    window.messages = [];
    const socket = window.socket = khatt.connect();
    socket.onmessage = ({ data }) => messages.push(JSON.parse(data));
    window.ended = new Promise((resolve) => (socket.onclose = () => resolve(true)));
    window.begun = new Promise((resolve) => (window.resolveBegun = resolve));
    socket.onopen = () => { socket.send(JSON.stringify({ type: "start", ...start })); socket.send(new ArrayBuffer(640)); };
    const wait = setInterval(() => speech.orders.some(({ type }) => type === "audio") && (clearInterval(wait), resolveBegun()), 5);
}"""


async def pretend(page) -> None:
    await page.evaluate("async () => { window.engines = await import('/static/engine/browser-engine.js'); }")
    await page.evaluate(PRETEND)


async def test_a_recording_with_ink_and_fixes(page, saved_hand):
    added = await page.evaluate(ADD, files(saved_hand))
    await pretend(page)
    await page.evaluate(RECORD, {"handwriting": added["id"], "language": "ar"})
    await page.evaluate("begun")
    await page.evaluate("say([], ['ذهبت'])")
    await page.evaluate("say(['ذهبت', 'في'], ['في'])")
    await page.evaluate("say(['ذهبت', 'في', 'في', 'البيت.'], [], 'finished')")
    assert await page.evaluate("ended")
    messages = await page.evaluate("messages")
    texts = [message for message in messages if message["type"] == "text"]
    assert texts[-1]["final"] is True
    shown = []
    for message in texts:
        shown[message["settled_from"]:] = message["words"]
    assert [(word["id"], word["text"], word["settled"]) for word in shown] == [
        (0, "ذهبت", True), (1, "في", True), (2, "في", True), (3, "البيت.", True)]
    hand = imitation.load(saved_hand)
    for word, seed in zip(shown, (0, 0, 1, 0)):  # the repeated word is no copy
        check_ink(word["ink"], hand.draw_word(word["text"], seed), hand.line_height)
    fixes = [message for message in messages if message["type"] == "fix"]
    assert fixes == [{"type": "fix", "from": 2, "to": 3, "text": "", "sure": True, "reason": "slip", "words": []}]
    assert messages.index(fixes[0]) > messages.index(next(text for text in texts if len(text["words"]) + text["settled_from"] == 4 or text["settled_from"] == 2))


async def test_a_recording_that_goes_over_to_english(page, saved_hand):
    """As the server does it: each word tells its language, only Arabic ones get ink, and fixes know the language."""
    added = await page.evaluate(ADD, files(saved_hand))
    await pretend(page)
    await page.evaluate("""() => {
        khatt.parts.abilities = async () => ({ languages: ["ar", "en", "ur"], harakat: true, notice: true });
        khatt.parts.addHarakat = async (words) => words.map((word) => word + "\u064e");
        khatt.able = null;
        const load = khatt.useLanguage;
        khatt.useLanguage = async (language) => { // as the engine of the app, which tells the languages
            const engine = await load(language);
            const connect = engine.connect.bind(engine);
            engine.connect = ({ onTranscript, ...others }) => connect({ ...others, onTranscript: (transcript, isFinal) => {
                const words = [...transcript.settled, ...transcript.newest];
                const languages = words.map((word) => (/[a-z]/i.test(word) ? "en" : "ar"));
                onTranscript({ ...transcript, languages, language: languages.at(-1) }, isFinal);
            } });
            return engine;
        };
    }""")
    await page.evaluate(RECORD, {"handwriting": added["id"], "language": "ar", "notice": True, "harakat": True})
    await page.evaluate("begun")
    await page.evaluate("say(['ذهبنا'], ['hello'])")
    await page.evaluate("say(['ذهبنا', 'asalm', 'alaykum', '2026'], [], 'finished')")
    assert await page.evaluate("ended")
    messages = await page.evaluate("messages")
    shown = []
    for message in (message for message in messages if message["type"] == "text"):
        shown[message["settled_from"]:] = message["words"]
    assert message["language"] == "ar"
    assert [(word["language"], bool(word["ink"])) for word in shown] == [("ar", True), ("en", False), ("en", False), ("ar", True)]
    [fix] = [message for message in messages if message["type"] == "fix"]
    assert (fix["text"], [word["ink"] for word in fix["words"]]) == ("Assalamu alaikum", [None, None])
    marked = {word["id"]: word["text"] for message in messages if message["type"] == "harakat" for word in message["words"]}
    assert marked == {0: "ذهبنا\u064e", 3: "2026\u064e"} and all(
        word["ink"] for message in messages if message["type"] == "harakat" for word in message["words"])


async def test_each_language_has_its_own_handwriting(page, saved_hand):
    ids = [(await page.evaluate(ADD, files(saved_hand)))["id"] for _ in range(2)]
    await pretend(page)
    await page.evaluate("""() => {
        khatt.drawn = {};
        const draw = khatt.inker.draw.bind(khatt.inker);
        khatt.inker.draw = (hand, text, ...order) => { khatt.drawn[text] = hand; return draw(hand, text, ...order); };
    }""")
    hands = {"handwritings": {"ar": ids[0], "ur": ids[1]}, "fixes": False}
    for wishes, drawn in (({"language": "ur"}, {"سلام": ids[1]}), ({"language": "en"}, {})):
        await page.evaluate("khatt.drawn = {}")
        await page.evaluate(RECORD, hands | wishes)
        await page.evaluate("begun")
        await page.evaluate("say(['سلام'], [], 'finished')")
        assert await page.evaluate("ended")
        assert await page.evaluate("khatt.drawn") == drawn


async def test_late_ink_and_no_ink(page, saved_hand):
    """Text must never wait for ink; a handwriting that is gone only means the standard font."""
    added = await page.evaluate(ADD, files(saved_hand))
    await pretend(page)
    await page.evaluate("""() => {
        const draw = khatt.inker.draw.bind(khatt.inker);
        khatt.inker.draw = async (...order) => { await new Promise((resolve) => setTimeout(resolve, 200)); return draw(...order); };
    }""")
    await page.evaluate(RECORD, {"handwriting": added["id"], "fixes": False})
    await page.evaluate("begun")
    await page.evaluate("say(['سلام'], [], 'finished')")
    assert await page.evaluate("ended")
    first, second = await page.evaluate("messages")
    assert (first["final"], first["words"][0]["ink"], second["final"], second["words"][0]["ink"]["width"] > 5) == (True, None, True, True)
    await page.evaluate("speech.orders.length = 0")
    await page.evaluate(RECORD, {"handwriting": "000000000000"})
    await page.evaluate("begun")
    await page.evaluate("say(['سلام'], [], 'finished')")
    assert await page.evaluate("ended")
    assert [message["words"][0]["ink"] for message in await page.evaluate("messages")] == [None]


async def test_an_english_recording_corrects_own_words(page):
    await page.evaluate("khatt.api.keepOwnWords([{ text: 'Muzaffar', heard: ['muzaffer'] }])")
    await pretend(page)
    await page.evaluate(RECORD, {"language": "en", "handwriting": "000000000000"})
    await page.evaluate("begun")
    await page.evaluate("say(['Hello', 'muzaffer,', 'asalm', 'alaykum'], [], 'finished')")
    assert await page.evaluate("ended")
    messages = await page.evaluate("messages")
    assert [(m["from"], m["to"], m["text"], m["sure"], m["reason"]) for m in messages if m["type"] == "fix"] == [
        (1, 2, "Muzaffar,", True, "own_word"), (2, 4, "Assalamu alaikum", True, "phrase")]
    assert "Assalamu alaikum" in await page.evaluate("khatt.words.ask('expected', { languages: ['en'], ownWords: [] }).then(({ en }) => en)")


@pytest.mark.parametrize("start", ['{"type":"stop"}', "[]", "null", "{", '{"type":"start","handwriting":5}', '{"type":"start","handwritings":{"ur":5}}', '{"type":"start","language":"xx"}',
                                   '{"type":"start","harakat":"yes"}'])
async def test_a_wrong_start_is_refused(page, start):
    messages = await page.evaluate("""async (start) => {
        const messages = [];
        const socket = khatt.connect();
        socket.onmessage = ({ data }) => messages.push(JSON.parse(data));
        const closed = new Promise((resolve) => (socket.onclose = resolve));
        socket.onopen = () => socket.send(start);
        await closed;
        return messages;
    }""", start)
    assert [message["type"] for message in messages] == ["error"]


async def test_a_recogniser_that_fails_or_a_page_that_leaves(page):
    await pretend(page)
    await page.evaluate(RECORD, {})
    await page.evaluate("begun")
    await page.evaluate("speech.dispatchEvent(new MessageEvent('message', { data: { type: 'failed', id: speech.id } }))")
    assert await page.evaluate("ended")
    assert [message["code"] for message in await page.evaluate("messages")] == ["speech_failed"]
    await page.evaluate("speech.orders.length = 0")
    await page.evaluate(RECORD, {})
    await page.evaluate("begun")
    await page.evaluate("socket.close()")
    await page.evaluate("say(['سلام'], [], 'finished')")
    assert await page.evaluate("[messages.length, speech.orders.at(-1).type]") == [0, "cancel"]


@pytest.mark.skipif(not (BUILT / "manifest.json").exists(), reason="not built: uv run python browser/build.py")
async def test_a_real_recording(page, server, saved_hand):
    """Everything real: the recogniser, harakat, ink and corrections, with a recording of 35 seconds sent at once."""
    added = await page.evaluate(ADD, files(saved_hand))
    able = await page.evaluate("khatt.api.abilities()")
    assert able.pop("downloads").keys() == {"ar", "en", "ur"}  # nothing is there yet
    assert able == {"languages": ["ar", "en", "ur"], "harakat": True, "fixes": True, "notice": True,
                    "hands": ["ar"]}  # this server has no files for learning
    assert await page.evaluate("khatt.api.addHarakat(['سلام', 'عليكم'])") != ["سلام", "عليكم"]
    assert (await page.evaluate("attempt(() => khatt.api.addHarakat(['a b']))"))["problem"] == "bad_request"
    messages = await page.evaluate("""async (handwriting) => {
        const wav = await (await fetch("/static/engine/samples/ar.wav")).arrayBuffer();
        const messages = [];
        const socket = khatt.connect();
        socket.onmessage = ({ data }) => messages.push(JSON.parse(data));
        const closed = new Promise((resolve) => (socket.onclose = resolve));
        socket.onopen = () => {
            socket.send(JSON.stringify({ type: "start", language: "ar", handwriting, harakat: true }));
            socket.send(wav.slice(44, 44 + 32000 * 12));
            socket.send(JSON.stringify({ type: "stop" }));
        };
        await closed;
        return messages;
    }""", added["id"])
    kinds = {message["type"] for message in messages}
    assert {"text", "harakat"} <= kinds and "error" not in kinds, kinds
    final = [message for message in messages if message["type"] == "text"][-1]
    assert final["final"] and all(word["ink"] for message in messages if message["type"] == "harakat" for word in message["words"])
    assert {method for method, _ in server.requests} <= {"GET", "HEAD"}  # nothing that was said was sent
