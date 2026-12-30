"""The device test page in a real Firefox, with the real engine and the built files."""
import os
from pathlib import Path

import pytest

from page_server import BUILT, PageServer

os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(__file__).resolve().parents[1] / "browser" / ".browsers")
from playwright.async_api import async_playwright, expect  # noqa: E402  (reads the path above)

pytestmark = pytest.mark.skipif(not (BUILT / "manifest.json").exists(), reason="not built: uv run python browser/build.py")
MINUTE = 60_000


@pytest.fixture
async def server(request):
    server = PageServer(isolated=request.node.get_closest_marker("not_isolated") is None)
    server.address = await server.start()
    yield server
    await server.stop()


@pytest.fixture
async def page(server):
    async with async_playwright() as playwright:
        browser = await playwright.firefox.launch(firefox_user_prefs={
            "media.navigator.streams.fake": True, "media.navigator.permission.disabled": True})
        context = await browser.new_context(viewport={"width": 390, "height": 844})
        page = await context.new_page()
        page.problems = []
        page.on("pageerror", lambda error: page.problems.append(str(error)))
        await page.goto(server.address)
        yield page
        assert page.problems == []
        await browser.close()


async def run_check(page) -> dict:
    """Press the button and wait for the numbers."""
    await page.click("#check")
    await expect(page.locator("#result, #problem:not(:empty)").first).to_be_visible(timeout=2 * MINUTE)
    assert await page.text_content("#problem") == ""
    rows = await page.locator("#numbers tr").all()
    return {await row.locator("th").text_content(): await row.locator("td").text_content() for row in rows}


async def test_check_with_harakat_then_offline(page, server):
    await page.check("#harakat")
    numbers = await run_check(page)
    print(numbers)
    right, spoken = numbers["Words written correctly"].split(" of ")
    assert int(right) >= 0.8 * int(spoken)
    assert any("\u064b" <= letter <= "\u0652" for letter in await page.text_content("#text"))
    # Everything is kept now. Without the server the engine must start again from what the browser has.
    kept = await page.evaluate("caches.open('khatt-engine').then((cache) => cache.keys()).then((keys) => keys.length)")
    assert kept > 10
    server.requests.clear()
    await page.route("**/engine-files/**", lambda route: route.abort())
    loaded = await page.evaluate("""async () => {
        const { BrowserEngine } = await import("/static/engine/browser-engine.js");
        const engine = await BrowserEngine.load({ folder: "/engine-files/", language: "ar", harakat: true });
        engine.close();
        return engine.memory;
    }""")
    assert loaded > 0
    assert not [path for _, path in server.requests if "engine-files" in path]


async def test_nothing_recorded_is_sent(page, server):
    await run_check(page)
    assert {method for method, _ in server.requests} <= {"GET", "HEAD"}


@pytest.mark.not_isolated
async def test_without_shared_memory(page):
    await page.check("input[value=en]")
    numbers = await run_check(page)
    print(numbers)
    assert numbers["Threads and program"].startswith("1,")


async def test_threads_that_do_not_start(page, server):
    """Some browsers promise shared memory and then refuse it. One thread must take over."""
    server.replaced["/static/engine/helper.js"] = "throw new Error('no helpers here');"
    await page.check("input[value=en]")
    numbers = await run_check(page)
    assert numbers["Threads and program"].startswith("1,")


async def test_device_that_falls_behind(page, server):
    """Giving up is a result as well, with a verdict and numbers."""
    source = (Path(__file__).resolve().parents[2] / "web/engine/browser-engine.js").read_text()
    server.replaced["/static/engine/browser-engine.js"] = source.replace("const TOO_SLOW = 30;", "const TOO_SLOW = 0.01;")
    await page.reload()
    await page.check("input[value=en]")
    numbers = await run_check(page)
    assert "One reading of the last seconds" in numbers
    assert await page.text_content("#verdict") == "Too slow"
    await expect(page.locator("#meaning")).to_contain_text("fell more than 30 seconds behind")
    await run_check(page)  # and it can be repeated


async def test_damaged_and_missing_files(page, server):
    server.damaged.add("ar")
    await page.click("#check")
    await expect(page.locator("#problem")).to_contain_text("damaged", timeout=MINUTE)
    server.damaged.clear()
    server.missing.add("ar")
    await page.click("#check")
    await expect(page.locator("#problem")).to_contain_text("download stopped", timeout=MINUTE)
    server.missing.clear()
    before = len(server.requests)
    await run_check(page)
    assert not [path for _, path in server.requests[before:] if "/voice." in path]  # was kept from the first try


async def test_word_times(page):
    """What web/engine/device/ needs: when each word was spoken. With and without expected phrases."""
    heard = await page.evaluate("""async () => {
        const { BrowserEngine } = await import("/static/engine/browser-engine.js");
        const engine = await BrowserEngine.load({ folder: "/engine-files/", language: "ar" });
        const sound = (await (await fetch("/static/engine/samples/ar.wav")).arrayBuffer()).slice(44, 44 + 9 * 32000);
        const listen = (expected) => new Promise((resolve) => {
            const socket = engine.connect({ onTranscript: (transcript, isFinal) => isFinal && resolve(transcript) });
            socket.onopen = () => {
                socket.send(JSON.stringify({ type: "start", language: "ar", expected }));
                for (let at = 0; at < sound.byteLength; at += 6400) socket.send(sound.slice(at, at + 6400));
                socket.send(JSON.stringify({ type: "stop" }));
            };
        });
        const heard = [await listen([]), await listen(["كاسا برانكا"])];
        engine.close();
        return heard;
    }""")
    for transcript in heard:
        assert len(transcript["times"]) == len(transcript["settled"]) > 10
        assert all(0 <= start <= end <= 10 for start, end in transcript["times"])


async def test_graphics_chip_button(page):
    """Firefox has no graphics chip for pages here; the page must say so and not fail."""
    await page.click("#gpu")
    await expect(page.locator("#verdict")).to_have_text("This browser offers no graphics chip", timeout=MINUTE)
    assert await page.text_content("#problem") == ""


async def test_full_storage(page):
    await page.evaluate("() => { Cache.prototype.put = () => Promise.reject(new DOMException('full', 'QuotaExceededError')); }")
    await run_check(page)
    await expect(page.locator("#meaning")).to_contain_text("does not keep the files")


async def test_speaking_and_arabic_texts(page):
    await page.click("#talk")
    await expect(page.locator("#talk")).to_have_text("Stop", timeout=MINUTE)
    await page.wait_for_timeout(1500)  # the pretend microphone hums; what matters is that starting and stopping work
    await page.click("#talk")
    await expect(page.locator("#talk")).to_have_text("Speak yourself", timeout=MINUTE)
    assert await page.text_content("#problem") == ""
    await page.click("#language")
    assert await page.get_attribute("html", "dir") == "rtl"
