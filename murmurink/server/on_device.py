"""The app when the visitor's browser does all the work: `python -m murmurink --on-device`.

This server then only hands out files, and has no address that takes anything. No sound, text, photo or handwriting can
reach it, because nothing here would receive it. docs/tickets/O3.md describes the browser's side.

The page finds "yes" in <meta name="khatt-on-device">, which web/backend.js reads.
"""
import hashlib
import json

from aiohttp import web

from murmurink.server import app as server

WORKER = "/service-worker.js"
# What index.html says for the app with a server, and what it says here instead.
SERVER_DOES_IT = '<meta name="khatt-on-device" content="no">'
BROWSER_DOES_IT = '<meta name="khatt-on-device" content="yes">'
# The page may run WebAssembly and share memory between threads. It may talk to this server only.
HEADERS = server.HEADERS | server.DEVICE_TEST_HEADERS
# Parts of web/ that this page never asks for: the Android app, the login, test pages with their recordings.
NOT_KEPT = ("service-worker.js", "leave-worker.js", "login", "engine/native-", "engine/samples/", "engine/test-", "engine/gpu",
            "engine/delay.js", "engine/learning/test.", "engine/learning/samples/")
KINDS = {".js", ".css", ".svg", ".woff2", ".bin", ".json"}

routes = web.RouteTableDef()


def create_app(site: str = "") -> web.Application:
    """`site` is the one public name to answer to, as for the app with a server."""
    app = web.Application(middlewares=[server.guard])
    app[server.SITE] = site
    app.add_routes(routes)
    app.router.add_static("/static", server.WEB)
    app.on_response_prepare.append(add_headers)
    return app


async def add_headers(request: web.Request, response: web.StreamResponse) -> None:
    """The same headers for everything: a worker needs those of its page."""
    response.headers.update(HEADERS)
    # A part of a model has its checksum in its name, so it never changes. All else is asked for again after an update.
    is_part = request.path.endswith(".gz") and response.status == 200
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if is_part else "no-cache"


def page_text() -> str:
    """index.html for a browser that does everything itself."""
    text = (server.WEB / "index.html").read_text(encoding="utf-8")
    if SERVER_DOES_IT not in text:
        raise RuntimeError(f"index.html has no {SERVER_DOES_IT}")
    return text.replace(SERVER_DOES_IT, BROWSER_DOES_IT)


def kept_files() -> dict[str, str]:
    """What the browser keeps for a start without a connection: each address with the checksum of its content.

    The lists of the models belong to it, because a page works only with the models that it was made for.
    """
    files = {"/": page_text().encode()}
    for path in sorted(server.WEB.rglob("*")):
        name = path.relative_to(server.WEB).as_posix()
        if path.suffix in KINDS and not name.startswith(NOT_KEPT):
            files[f"/static/{name}"] = path.read_bytes()
    for address, folder in (("engine-files", server.ENGINE_FILES), ("learning-files", server.LEARNING_FILES)):
        if (folder / "manifest.json").is_file():
            files[f"/{address}/manifest.json"] = (folder / "manifest.json").read_bytes()
    return {address: checksum(content) for address, content in files.items()}


def checksum(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


@routes.get("/")
async def page(_):
    return web.Response(text=page_text(), content_type="text/html")


@routes.get(WORKER)
async def service_worker(_):
    """web/service-worker.js with the list of files before it. Any change of a file changes it, and that is how a browser
    notices a new version. The headers count too, because the browser keeps them with the files."""
    files = kept_files()
    version = checksum(json.dumps([files, HEADERS]).encode())[:16]
    code = (server.WEB / "service-worker.js").read_text(encoding="utf-8")
    return web.Response(text=f"const PAGE = {json.dumps({'version': version, 'files': files})};\n{code}",
                        content_type="text/javascript")


@routes.get(r"/engine-files/{file:[\w-][\w.-]*}")
async def engine_file(request):
    return server.file_in(server.ENGINE_FILES, request)


@routes.get(r"/learning-files/{file:[\w-][\w.-]*}")
async def learning_file(request):
    return server.file_in(server.LEARNING_FILES, request)
