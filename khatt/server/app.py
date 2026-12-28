"""Routes, and the check that every request comes from this app's own page."""
import logging
from pathlib import Path
from types import ModuleType

from aiohttp import WSCloseCode, web
from yarl import URL

from khatt.handwriting import HandwritingMethod
from khatt.server.dictation import Dictation
from khatt.server.fixer import Fixer
from khatt.server.handwritings import Handwritings
from khatt.server.harakat import Harakat
from khatt.server.inker import MAX_WORD, Inker
from khatt.server.learning import Learning
from khatt.server.own_words import OwnWords
from khatt.server.problems import Problem
from khatt.server.uploads import MAX_PAGES, read_form
from khatt.speech import SpeechEngine

log = logging.getLogger(__name__)

WEB = Path(__file__).resolve().parents[2] / "web"
MAX_WORDS = 200  # in one request for ink or harakat; the page splits longer texts
MAX_AUDIO_MESSAGE = 64 * 1024
LOCAL_NAMES = {"127.0.0.1", "localhost"}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; object-src 'none'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}

ENGINE = web.AppKey("engine", SpeechEngine)
FIXER = web.AppKey("fixer", Fixer)
HARAKAT = web.AppKey("harakat", Harakat)
HANDWRITINGS = web.AppKey("handwritings", Handwritings)
INKER = web.AppKey("inker", Inker)
LEARNING = web.AppKey("learning", Learning)
OWN_WORDS = web.AppKey("own_words", OwnWords)
DICTATIONS = web.AppKey("dictations", set)
SITE = web.AppKey("site", str)  # public name behind an HTTPS proxy, or empty

routes = web.RouteTableDef()


def create_app(engine: SpeechEngine, method: HandwritingMethod, data: Path, site: str = "",
               harakat: ModuleType | None = None, phrases: ModuleType | None = None,
               slips: ModuleType | None = None) -> web.Application:
    """Build the app around a speech engine, a handwriting method and a data folder.

    `site` is the one public name to answer to, when an HTTPS proxy on this machine passes requests on.
    `harakat` is the module that adds them (khatt.harakat); without it the page does not offer them.
    `phrases` and `slips` look for fixes (khatt.fixes); an app without them sends none.
    """
    app = web.Application(middlewares=[guard, explain_problems])
    app[ENGINE] = engine
    app[HARAKAT] = Harakat(harakat)
    app[HANDWRITINGS] = Handwritings(data, method)
    app[FIXER] = Fixer(phrases, slips)
    app[OWN_WORDS] = OwnWords(data)
    app[INKER] = Inker(app[HANDWRITINGS])
    app[LEARNING] = Learning(method, app[HANDWRITINGS], app[INKER])
    app[DICTATIONS] = set()
    app[SITE] = site
    app.add_routes(routes)
    app.router.add_static("/static", WEB)
    app.on_response_prepare.append(add_headers)
    app.on_shutdown.append(close_dictations)
    app.on_cleanup.append(clean_up)
    return app


async def add_headers(request: web.Request, response: web.StreamResponse) -> None:
    """Security headers, and no stale page after an update."""
    response.headers.update(HEADERS)
    response.headers.setdefault("Cache-Control", "no-cache")


async def close_dictations(app: web.Application) -> None:
    """Let the server stop while somebody is dictating."""
    for dictation in set(app[DICTATIONS]):
        await dictation.socket.close(code=WSCloseCode.GOING_AWAY)


async def clean_up(app: web.Application) -> None:
    app[LEARNING].discard()
    app[INKER].close()
    app[HARAKAT].close()
    app[FIXER].close()


def is_listening(app: web.Application) -> bool:
    """Whether somebody is dictating. One that only waits for late ink does not count."""
    return any(not dictation.final_sent for dictation in app[DICTATIONS])


def is_local(request: web.Request) -> bool:
    """Whether the request is addressed to this app and was made by its own page.

    Checking Host stops a website that points its own name at 127.0.0.1. Checking Origin stops a
    website that calls this app directly. Browsers send Origin with every WebSocket and every
    request that changes something, so there it must be present.
    """
    host = request.headers.get("Host", "")
    if host and host == request.app[SITE]:
        page_origin = f"https://{host}"
    else:
        try:
            if URL(f"http://{host}").host not in LOCAL_NAMES:
                return False
        except ValueError:
            return False
        page_origin = f"http://{host}"
    origin = request.headers.get("Origin")
    if origin is None:
        opens_socket = request.headers.get("Upgrade", "").lower() == "websocket"
        return request.method in ("GET", "HEAD") and not opens_socket
    return origin == page_origin


@web.middleware
async def guard(request: web.Request, handler):
    """Refuse requests from other websites and other names."""
    if not is_local(request):
        log.warning("Refused a request with Host %r and Origin %r",
                    request.headers.get("Host"), request.headers.get("Origin"))
        return web.json_response(Problem("not_local").as_dict(), status=403)
    return await handler(request)


@web.middleware
async def explain_problems(request: web.Request, handler):
    """Turn problems into JSON that the page can show."""
    try:
        return await handler(request)
    except Problem as problem:
        return web.json_response(problem.as_dict(), status=problem.status)


async def read_json(request: web.Request) -> dict:
    """The request's JSON object."""
    try:
        content = await request.json()
    except ValueError as error:
        raise Problem("bad_request") from error
    if not isinstance(content, dict):
        raise Problem("bad_request")
    return content


@routes.get("/")
async def page(request):
    return web.FileResponse(WEB / "index.html")


@routes.get("/ws/dictate")
async def dictate(request):
    socket = web.WebSocketResponse(max_msg_size=MAX_AUDIO_MESSAGE)
    await socket.prepare(request)
    if is_listening(request.app):
        # Two recordings at once would make both too slow on this processor.
        return await refuse(socket, "busy")
    if request.app[LEARNING].is_running:
        return await refuse(socket, "learning_now")
    dictation = Dictation(socket, request.app[ENGINE], request.app[INKER], request.app[HARAKAT],
                          request.app[FIXER], request.app[OWN_WORDS])
    request.app[DICTATIONS].add(dictation)
    try:
        await dictation.run()
    finally:
        request.app[DICTATIONS].discard(dictation)
        await socket.close()
    return socket


async def refuse(socket: web.WebSocketResponse, code: str) -> web.WebSocketResponse:
    """Say why a dictation cannot start."""
    await socket.send_json(Problem(code).as_dict())
    await socket.close()
    return socket


@routes.get("/api/abilities")
async def abilities(request):
    """What is installed, so that the page offers nothing that cannot work."""
    return web.json_response({"languages": request.app[ENGINE].languages(),
                              "harakat": request.app[HARAKAT].installed(), "fixes": True})


@routes.get("/api/words")
async def own_words(request):
    """The words that the user taught Khatt."""
    return web.json_response({"words": request.app[OWN_WORDS].words})


@routes.put("/api/words")
async def replace_own_words(request):
    """Take a new list in the place of the old one."""
    request.app[OWN_WORDS].replace(await read_json(request))
    return await own_words(request)


@routes.post("/api/harakat")
async def add_harakat(request):
    """The same words with harakat."""
    words = (await read_json(request)).get("words")
    if not isinstance(words, list) or len(words) > MAX_WORDS or not all(map(is_text, words)):
        raise Problem("bad_request")
    if not request.app[HARAKAT].installed():
        raise Problem("bad_request")  # the page offers only what /api/abilities names
    try:
        # Nobody writes words this long; one endless "word" would keep the model busy for minutes.
        marked = iter(await request.app[HARAKAT].add([word for word in words if len(word) <= MAX_WORD]))
        return web.json_response({"words": [next(marked) if len(word) <= MAX_WORD else word for word in words]})
    except Exception as error:
        log.exception("Harakat could not be added")
        raise Problem("harakat_failed", 500) from error


def is_text(word) -> bool:
    """Whether this is one written word."""
    return isinstance(word, str) and word != "" and not any(c.isspace() for c in word)


@routes.get("/api/handwritings")
async def list_handwritings(request):
    return web.json_response(request.app[HANDWRITINGS].all())


@routes.patch("/api/handwritings/{id}")
async def rename_handwriting(request):
    name = (await read_json(request)).get("name")
    return web.json_response(request.app[HANDWRITINGS].rename(request.match_info["id"], name))


@routes.delete("/api/handwritings/{id}")
async def delete_handwriting(request):
    request.app[HANDWRITINGS].delete(request.match_info["id"])
    request.app[INKER].forget(request.match_info["id"])
    return web.Response(status=204)


@routes.post("/api/handwritings/{id}/words")
async def draw_words(request):
    """Ink for a list of {"text", "seed"}. A word that cannot be drawn gives null."""
    words = (await read_json(request)).get("words")
    if not isinstance(words, list) or len(words) > MAX_WORDS or not all(map(is_word, words)):
        raise Problem("bad_request")
    inks = []
    await request.app[INKER].open(request.match_info["id"])  # an empty list only gets it ready
    for word in words:
        try:
            inks.append(await request.app[INKER].reference(request.match_info["id"], word["text"], word["seed"]))
        except Problem as problem:
            if problem.code != "bad_word":
                raise
            inks.append(None)
        except Exception:
            log.exception("Drawing a word failed")  # the other words must still get their ink
            inks.append(None)
    return web.json_response(inks)


def is_word(word) -> bool:
    """Whether this is {"text": str, "seed": small whole number}."""
    return (isinstance(word, dict) and isinstance(word.get("text"), str)
            and type(word.get("seed")) is int and 0 <= word["seed"] < 1000)


@routes.get("/api/handwritings/{id}/ink.png")
async def ink_picture(request):
    seed = request.query.get("seed", "")
    if not (seed.isascii() and seed.isdigit() and len(seed) <= 3):
        raise Problem("bad_request")
    handwriting, inker = request.match_info["id"], request.app[INKER]
    ink = await inker.draw(handwriting, request.query.get("word", ""), int(seed))
    if request.query.get("revision", "") != inker.revisions[handwriting]:
        raise Problem("not_found", 404)  # an old address must not bring, and keep in caches, the new ink
    # The same word, seed and revision always give the same ink, and ids are never used twice.
    headers = {"Cache-Control": "private, max-age=31536000, immutable"}
    return web.Response(body=ink.png, content_type="image/png", headers=headers)


@routes.post("/api/learn")
async def learn(request):
    return await start_learning(request)


@routes.post("/api/handwritings/{id}/pages")
async def learn_with_more_pages(request):
    """Learn a saved handwriting again from its own pages and new ones. Nothing changes until `replace`."""
    handwriting = request.match_info["id"]
    saved = request.app[HANDWRITINGS].count_pages(handwriting)
    if saved >= MAX_PAGES:
        raise Problem("no_room", 409)
    return await start_learning(request, handwriting, saved)


async def start_learning(request, improves: str | None = None, saved: int = 0) -> web.Response:
    """Read the form and start a job, unless somebody is dictating: both need the processor."""
    if is_listening(request.app):
        raise Problem("listening_now", 409)
    files, texts = await read_form(request, saved)
    if is_listening(request.app):  # started during the upload
        raise Problem("listening_now", 409)
    return web.json_response(request.app[LEARNING].start(files, texts, improves).as_dict(), status=202)


@routes.get("/api/learn/{id}")
async def learning_progress(request):
    return web.json_response(request.app[LEARNING].find(request.match_info["id"]).as_dict())


@routes.delete("/api/learn/{id}")
async def discard_learning(request):
    learning = request.app[LEARNING]
    learning.find(request.match_info["id"])
    learning.discard()
    return web.Response(status=204)


@routes.post("/api/learn/{id}/save")
async def save_learned(request):
    name = (await read_json(request)).get("name")
    return web.json_response(await request.app[LEARNING].save(request.match_info["id"], name), status=201)


@routes.post("/api/learn/{id}/replace")
async def replace_with_learned(request):
    """Put the learned version in the place of the saved one that it improves."""
    if is_listening(request.app):
        raise Problem("listening_now", 409)  # the words of one recording must not come in two versions
    return web.json_response(await request.app[LEARNING].replace(request.match_info["id"]))
