"""The engine in a real Firefox, on recordings, at the speed of the browser:
`uv run python tests/engine/bench.py PROGRAM LANGUAGE HELPERS SLOWER OUT.json clip.wav...`

PROGRAM is a name of models/browser/manifest.json or the path of a .wasm file. HELPERS: threads besides the first.
"""
import asyncio
import gzip
import json
import os
import statistics
import sys
from pathlib import Path

from aiohttp import web

PROJECT = Path(__file__).resolve().parents[2]
BUILT = PROJECT / "models" / "browser"
HEADERS = {  # what a page needs for threads and WebAssembly
    "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'"}
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(PROJECT / "tests" / "browser" / ".browsers")

from playwright.async_api import async_playwright  # noqa: E402  (reads the path above)


def read(name: str) -> bytes:
    """A built file, or any file by its path."""
    if "/" in name:
        return Path(name).read_bytes()
    parts = json.loads((BUILT / "manifest.json").read_text())[name]
    return b"".join(gzip.decompress((BUILT / part["file"]).read_bytes()) for part in parts)


async def add_headers(_request, response) -> None:
    response.headers.update(HEADERS)


async def send_file(request) -> web.Response:
    return web.Response(body=read(request.match_info["name"]))


async def blank(_request) -> web.Response:
    return web.Response(text="<!doctype html><title>bench</title>", content_type="text/html")


async def serve() -> tuple[web.AppRunner, str]:
    """A server for this program only, on a free port."""
    app = web.Application()
    app.on_response_prepare.append(add_headers)
    app.router.add_get("/", blank)
    app.router.add_get("/file/{name:.+}", send_file)
    app.router.add_static("/web", PROJECT / "web")
    app.router.add_static("/tests", PROJECT / "tests" / "engine")
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    return runner, f"http://127.0.0.1:{runner.addresses[0][1]}/"


MEASURE = """(job) => new Promise((resolve) => {
  const worker = new Worker("/tests/bench-worker.js", { type: "module" });
  worker.onerror = (event) => resolve({ error: event.message || "the worker did not start" });
  worker.onmessage = ({ data }) => { worker.terminate(); resolve(data); };
  worker.postMessage(job);
})"""


async def main(program, language, helpers, slower, out, *clips) -> None:
    runner, address = await serve()
    results = []
    async with async_playwright() as playwright:
        browser = await playwright.firefox.launch()
        page = await browser.new_page()
        await page.goto(address)
        for clip in clips:
            result = await page.evaluate(MEASURE, {
                "program": program, "language": language, "clip": str(Path(clip).resolve()),
                "helpers": int(helpers), "slower": float(slower)})
            if "error" in result:
                sys.exit(result["error"])
            spent = sorted(result["spent"])
            print(f"{Path(clip).stem}: {result['seconds']:.0f} s, busy {100 * result['busy'] / result['seconds']:.0f}%, "
                  f"{len(spent)} readings of {1000 * statistics.median(spent):.0f} ms "
                  f"(95%: {1000 * spent[int(0.95 * (len(spent) - 1))]:.0f}), finish {result['finish_ms']:.0f} ms, "
                  f"compile {result['compile_ms']:.0f}, load {result['load_ms']:.0f} ms, "
                  f"memory {result['memory'] / 1e6:.0f} MB, load average {os.getloadavg()[0]:.1f}", flush=True)
            results.append({"id": Path(clip).stem.removeprefix("devnopause_").removeprefix("devlong_"), **result})
        await browser.close()
    await runner.cleanup()
    Path(out).write_text(json.dumps(results, ensure_ascii=False))


asyncio.run(main(*sys.argv[1:]))
