"""Serves web/browser-test.html with the headers it needs: `uv run python tests/engine/page_server.py`, then open the
address that it prints. In the app itself murmurink/server/app.py does the same."""
import asyncio
import json
from pathlib import Path

from aiohttp import web

PROJECT = Path(__file__).resolve().parents[2]
BUILT = PROJECT / "models" / "browser"
HEADERS = {
    "Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache",
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; object-src 'none'"}
ISOLATION = ("Cross-Origin-Opener-Policy", "Cross-Origin-Embedder-Policy")


class PageServer:
    """A server for one test on a free port. `damaged` and `missing` hold names of files to spoil;
    `replaced` holds other content for an address, and `requests` lists what the page asked for."""

    def __init__(self, isolated: bool = True):
        self.isolated = isolated
        self.damaged, self.missing, self.replaced, self.requests = set(), set(), {}, []

    async def start(self, port: int = 0) -> str:
        """Returns the address of the test page."""
        app = web.Application(middlewares=[self.replace])
        app.on_response_prepare.append(self.add_headers)
        app.router.add_get("/engine-files/{file}", self.engine_file)
        app.router.add_static("/static", PROJECT / "web")
        self.runner = web.AppRunner(app)
        await self.runner.setup()
        await web.TCPSite(self.runner, "127.0.0.1", port).start()
        return f"http://127.0.0.1:{self.runner.addresses[0][1]}/static/browser-test.html"

    @web.middleware
    async def replace(self, request, handler) -> web.StreamResponse:
        if request.path in self.replaced:
            return web.Response(text=self.replaced[request.path], content_type="text/javascript")
        return await handler(request)

    async def add_headers(self, request, response) -> None:
        self.requests.append((request.method, request.path))
        response.headers.update({name: value for name, value in HEADERS.items() if self.isolated or name not in ISOLATION})

    async def engine_file(self, request) -> web.StreamResponse:
        file = request.match_info["file"]
        known = {"manifest.json", "engine-source.tar.gz"} | {part["file"] for parts in json.loads((BUILT / "manifest.json").read_text()).values()
                                     for part in parts}
        name = file.split(".")[0]
        if file not in known or name in self.missing:
            raise web.HTTPNotFound
        if name in self.damaged:
            other = next(entry for entry in known if entry.startswith("voice."))
            return web.FileResponse(BUILT / other)  # a whole file, but not the right one
        return web.FileResponse(BUILT / file, headers={"Content-Type": "application/octet-stream"})

    async def stop(self) -> None:
        await self.runner.cleanup()


async def main() -> None:
    """Serve until Ctrl+C."""
    print(await PageServer().start(), flush=True)
    await asyncio.Event().wait()


if __name__ == "__main__":
    asyncio.run(main())
