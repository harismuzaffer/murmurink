"""Learns handwritings in Firefox with web/engine/learning/, for the tests and for measuring:

    uv run python tests/engine/test_learning_browser.py page.jpg [more pages of the same writer]

prints how long it took and the memory of Firefox. The files come from browser/learning/build.py."""
import asyncio
import json
import os
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from aiohttp import web

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))  # when it is started as a program
from murmurink.server.app import DEVICE_TEST_HEADERS, HEADERS  # noqa: E402

FILES = Path(os.environ.get("KHATT_LEARNING_FILES", PROJECT / "models" / "browser-learning"))
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(PROJECT / "tests" / "browser" / ".browsers"))
ISOLATION = ("Cross-Origin-Opener-Policy", "Cross-Origin-Embedder-Policy")

# Keeps the results in the page's memory until the test asks for them.
LEARN = """async ({ addresses, texts, threads, stopAfter, language, writes }) => {
    const { learnHandwriting } = await import("/static/engine/learning/learn.js");
    const pages = [];
    for (const [i, address] of addresses.entries()) {
        pages.push({ file: await (await fetch(address)).blob(), text: texts[i] ?? "" });
    }
    const [progress, control, start] = [[], new AbortController(), performance.now()];
    const onProgress = (share) => {
        progress.push([share, (performance.now() - start) / 1000]);
        if (share >= stopAfter) control.abort(new Error("stopped by the user"));
    };
    try {
        const learned = await learnHandwriting(pages, { folder: "/learning-files/", onProgress, signal: control.signal, threads: threads ?? undefined,
                                                          language, writes });
        const seconds = (performance.now() - start) / 1000;
        // In pieces, because the memory that this page uses is measured.
        const text = (bytes) => {
            const pieces = [];
            for (let i = 0; i < bytes.length; i += 3000) pieces.push(btoa(String.fromCharCode(...bytes.subarray(i, i + 3000))));
            return pieces.join("");
        };
        return { seconds, helpers: learned.helpers, memory: learned.memory, progress,
                 profile: text(learned.profile), ink: text(learned.ink) };
    } catch (error) {
        return { problem: error.code ?? null, page: error.page ?? null, message: error.message, progress,
                 seconds: (performance.now() - start) / 1000 };
    }
}"""


class LearningPage:
    """An empty page in Firefox on which handwritings can be learned."""

    def __init__(self, page, uploads: dict[str, bytes]):
        self.page = page
        self.uploads = uploads

    async def learn(self, pages: list[bytes], texts=(), threads: int | None = None, stop_after: float = 2.0,
                    language: str = "ar", writes: str = "ar") -> dict:
        """What the page got: { profile, ink } in base64, or { problem, page }."""
        self.uploads.clear()
        self.uploads.update({f"{number}": content for number, content in enumerate(pages)})
        addresses = [f"/uploads/{name}" for name in self.uploads]
        return await self.page.evaluate(LEARN, {"addresses": addresses, "texts": list(texts), "threads": threads,
                                                "stopAfter": stop_after, "language": language, "writes": writes})


@asynccontextmanager
async def learning_page(isolated: bool = True):
    """Starts a server and Firefox. `isolated` allows the page to share memory between threads."""
    from playwright.async_api import async_playwright
    uploads = {}

    async def upload(request):
        return web.Response(body=uploads[request.match_info["name"]], content_type="application/octet-stream")

    async def empty(_):
        return web.Response(text="<!doctype html><title>Learning</title>", content_type="text/html")

    async def add_headers(_, response):
        headers = HEADERS | DEVICE_TEST_HEADERS
        response.headers.update({name: value for name, value in headers.items() if isolated or name not in ISOLATION})

    app = web.Application()
    app.on_response_prepare.append(add_headers)
    app.router.add_get("/", empty)
    app.router.add_get("/uploads/{name}", upload)
    app.router.add_static("/static", PROJECT / "web")
    app.router.add_static("/learning-files", FILES)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    try:
        async with async_playwright() as playwright:
            browser = await playwright.firefox.launch()
            page = await browser.new_page()
            page.on("console", lambda message: print(f"[page] {message.text}", file=sys.stderr))
            await page.goto(f"http://127.0.0.1:{runner.addresses[0][1]}/")
            yield LearningPage(page, uploads)
            await browser.close()
    finally:
        await runner.cleanup()


# ---------- measuring ----------
def own_processes() -> list[int]:
    """All processes that this one started, directly or not."""
    children = {}
    for entry in filter(str.isdigit, os.listdir("/proc")):
        try:
            parent = int(Path(f"/proc/{entry}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except OSError:
            continue  # it ended meanwhile
        children.setdefault(parent, []).append(int(entry))
    found, waiting = [], [os.getpid()]
    while waiting:
        own = children.get(waiting.pop(), [])
        found += own
        waiting += own
    return found


def page_memory() -> float:
    """MB that the largest of Firefox's page processes has for itself."""
    most = 0.0
    for process in own_processes():
        try:
            if b"-contentproc" not in Path(f"/proc/{process}/cmdline").read_bytes():
                continue
            lines = Path(f"/proc/{process}/smaps_rollup").read_text().splitlines()[1:]
        except OSError:
            continue
        sizes = dict(line.split(":") for line in lines)
        most = max(most, sum(int(sizes[key].split()[0]) for key in ("Private_Dirty", "Private_Clean")) / 1000)
    return most


async def measure(files: list[str]) -> None:
    async with learning_page(isolated="--one-thread" not in files) as page:
        await asyncio.sleep(1)
        empty, seen, is_over = page_memory(), [], False

        async def watch():
            while not is_over:
                seen.append((await asyncio.to_thread(page_memory), time.time() - start))
                await asyncio.sleep(0.05)
        start = time.time()
        watching = asyncio.create_task(watch())
        result = await page.learn([Path(file).read_bytes() for file in files if not file.startswith("--")])
        is_over = True
        await watching
    # Afterwards, this page takes memory for turning the result into text.
    seen = [(memory, second) for memory, second in seen if second <= result["seconds"]]
    print(json.dumps({"seconds": round(result["seconds"], 1), "peak_mb": round(max(seen)[0]),
                      "peak_at": round(max(seen)[1], 1), "empty_mb": round(empty),
                      "load": os.getloadavg()[0], **{key: result.get(key) for key in ("helpers", "memory", "problem", "page", "message")}}))
    if out := os.environ.get("KHATT_LEARNING_OUT"):
        import base64
        Path(out).mkdir(parents=True, exist_ok=True)
        for key, name in (("profile", "profile.json"), ("ink", "ink.npz")):
            if key in result:
                (Path(out) / name).write_bytes(base64.b64decode(result[key]))
        (Path(out) / "times.json").write_text(json.dumps({"progress": result["progress"], "memory": seen}))


if __name__ == "__main__":
    asyncio.run(measure(sys.argv[1:]))
