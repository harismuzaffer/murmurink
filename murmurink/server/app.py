"""Routes, and the check that every request comes from this app's own page."""
import asyncio
import html
import json
import logging
from functools import wraps
from pathlib import Path
from types import ModuleType

from aiohttp import WSCloseCode, web
from yarl import URL

from murmurink.accounts import Accounts
from murmurink.accounts.web import ACCOUNTS, SESSION, connect
from murmurink.handwriting import HandwritingMethod
from murmurink.server.backup import pack, pack_all
from murmurink.server.dictation import Dictation
from murmurink.server.fixer import Fixer
from murmurink.server.harakat import Harakat
from murmurink.server.inker import MAX_WORD
from murmurink.server.places import ONLY_ONE, Places
from murmurink.server.problems import Problem
from murmurink.server.turns import MAX_LEARNERS, MAX_UPLOADS, Recording, Turns
from murmurink.server.uploads import read_form
from murmurink.speech import SpeechEngine

log = logging.getLogger(__name__)

WEB = Path(__file__).resolve().parents[2] / "web"
ENGINE_FILES = WEB.parent / "models" / "browser"  # for recognising speech in the browser; browser/build.py makes them
LEARNING_FILES = WEB.parent / "models" / "browser-learning"  # for learning a handwriting there; from browser/learning/build.py
MAX_WORDS = 200  # in one request for ink or harakat; the page splits longer texts
MAX_AUDIO_MESSAGE = 64 * 1024
NOBODY = '<meta name="khatt-account" content="">'  # in index.html
LOCAL_NAMES = {"127.0.0.1", "localhost"}
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data:; object-src 'none'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
}
# Only for the device test and its workers: WebAssembly, and shared memory for several threads.
DEVICE_TEST = ("/static/browser-test.html", "/static/engine/")
DEVICE_TEST_HEADERS = {
    "Content-Security-Policy": HEADERS["Content-Security-Policy"] + "; script-src 'self' 'wasm-unsafe-eval'",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
}

MAX_HANDWRITINGS = 10  # of one account
UPLOAD_SECONDS = 600
TIDY_EVERY = 20  # seconds
QUIET_SECONDS = 180  # without a word, after which somebody else may have the turn

ENGINE = web.AppKey("engine", SpeechEngine)
FIXER = web.AppKey("fixer", Fixer)
HARAKAT = web.AppKey("harakat", Harakat)
METHOD = web.AppKey("method", HandwritingMethod)
PLACES = web.AppKey("places", Places)
TURNS = web.AppKey("turns", Turns)
SITE = web.AppKey("site", str)  # public name behind an HTTPS proxy, or empty

routes = web.RouteTableDef()


def create_app(engine: SpeechEngine, method: HandwritingMethod, data: Path, site: str = "",
               harakat: ModuleType | None = None, phrases: ModuleType | None = None,
               slips: ModuleType | None = None, accounts: Accounts | None = None) -> web.Application:
    """Build the app around a speech engine, a handwriting method and a data folder.

    `site` is the one public name to answer to, when an HTTPS proxy on this machine passes requests on.
    `harakat` is the module that adds them (murmurink.harakat); without it the page does not offer them.
    `phrases` and `slips` look for fixes (murmurink.fixes); an app without them sends none.
    With `accounts` everybody has to log in and has a place of their own; the app closes them at the end.
    Without them there is no login, and everything is directly in `data`.
    """
    app = web.Application(middlewares=[guard, explain_problems])
    app[ENGINE] = engine
    app[METHOD] = method
    app[HARAKAT] = Harakat(harakat)
    app[FIXER] = Fixer(phrases, slips)
    app[SITE] = site
    if accounts:
        app[PLACES] = Places(accounts.folder, method, MAX_LEARNERS, MAX_HANDWRITINGS)
        connect(app, accounts, lambda account: stop_ended(app, account))
    else:
        app[PLACES] = Places(lambda _: data, method, MAX_LEARNERS)
        with app[PLACES].open(ONLY_ONE):
            pass  # makes the folder and finishes what a crash interrupted
    app[TURNS] = Turns(app[PLACES])
    app.add_routes(routes)
    app.router.add_static("/static", WEB)
    app.on_response_prepare.append(add_headers)
    app.cleanup_ctx.append(keep_tidy)
    app.on_shutdown.append(close_dictations)
    app.on_cleanup.append(clean_up)
    return app


def personal(handler):
    """Give a handler the place of the person who asks, as its second argument. The account comes from the
    login only, never from the request."""
    @wraps(handler)
    async def run(request: web.Request):
        with request.app[PLACES].open(account_of(request)) as place:
            return await handler(request, place)
    return run


def account_of(request: web.Request) -> str:
    """The id of the account that is logged in."""
    return request[SESSION].account.id if ACCOUNTS in request.app else ONLY_ONE


async def add_headers(request: web.Request, response: web.StreamResponse) -> None:
    """Security headers, no stale page after an update, and nothing personal in the browser's cache."""
    response.headers.update(HEADERS)
    if request.path.startswith(DEVICE_TEST):
        response.headers.update(DEVICE_TEST_HEADERS)
    response.headers.setdefault("Cache-Control", "no-store" if request.path.startswith("/api/") else "no-cache")


async def close_dictations(app: web.Application) -> None:
    """Let the server stop while somebody is dictating."""
    for dictation in list(app[TURNS].dictations):
        await dictation.socket.close(code=WSCloseCode.GOING_AWAY)


async def clean_up(app: web.Application) -> None:
    app[PLACES].close()
    app[HARAKAT].close()
    app[FIXER].close()


# --- When a login ends

async def stop_ended(app: web.Application, account: str) -> None:
    """Stop what was opened with sessions that are over. For a closed account that is everything."""
    accounts, places = app[ACCOUNTS], app[PLACES]
    is_closed = all(one.id != account for one in accounts.all())
    sessions = {session["id"] for session in accounts.sessions(account)}
    for dictation, recording in list(app[TURNS].dictations.items()):
        if recording.account == account and recording.session.id not in sessions:
            await end_dictation(dictation, "logged_out")
    if not sessions:
        places.drop_preview(account)
    if is_closed:
        await places.close_place(account)
        app[FIXER].forget()


async def end_dictation(dictation: Dictation, code: str) -> None:
    """Close a dictation from outside. The page keeps the words it has."""
    try:
        await dictation.report(Problem(code))
    except ConnectionError:
        log.info("A browser had left before its dictation was closed")
    await dictation.socket.close()


async def keep_tidy(app: web.Application):
    """Runs beside the app: ends what nobody would end otherwise."""
    async def go_on() -> None:
        while True:
            await asyncio.sleep(TIDY_EVERY)
            try:
                await tidy(app)
            except Exception:
                log.exception("Tidying up failed; it is tried again soon")

    task = asyncio.create_task(go_on())
    yield
    task.cancel()


async def tidy(app: web.Application) -> None:
    """Drop forgotten previews. With accounts, also end dictations of old sessions and those without any words."""
    app[PLACES].drop_forgotten_previews()
    if ACCOUNTS not in app:
        return
    for dictation, recording in list(app[TURNS].dictations.items()):
        if recording.session.expires <= app[ACCOUNTS].clock():
            await end_dictation(dictation, "logged_out")
        elif recording.quiet_seconds(dictation) > QUIET_SECONDS:
            await end_dictation(dictation, "too_quiet")


# --- For every request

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


# --- Routes

@routes.get("/")
async def page(request):
    """The page. With accounts it also says whose page it is, which web/account.js reads."""
    if ACCOUNTS not in request.app:
        return web.FileResponse(WEB / "index.html")
    account = request[SESSION].account
    whose = html.escape(json.dumps({"id": account.id, "name": account.name, "role": account.role}))
    text = (WEB / "index.html").read_text(encoding="utf-8").replace(NOBODY, NOBODY.replace('""', f'"{whose}"'))
    return web.Response(text=text, content_type="text/html", headers={"Cache-Control": "no-store"})


@routes.get("/service-worker.js")
async def leave_worker(_):
    """Frees browsers that keep the page of a server started with --on-device (murmurink/server/on_device.py)."""
    return web.FileResponse(WEB / "leave-worker.js")


@routes.get(r"/engine-files/{file:[\w-][\w.-]*}")
async def engine_file(request):
    """A program or model for the browser. A route and not a static folder, so that it needs the login."""
    return file_in(ENGINE_FILES, request)


@routes.get(r"/learning-files/{file:[\w-][\w.-]*}")
async def learning_file(request):
    """Like engine_file. The reader's licence is not settled, so these files must never be public."""
    return file_in(LEARNING_FILES, request)


def file_in(folder, request):
    path = folder / request.match_info["file"]
    if not path.is_file():
        raise web.HTTPNotFound
    return web.FileResponse(path)


@routes.get("/ws/dictate")
@personal
async def dictate(request, place):
    socket = web.WebSocketResponse(max_msg_size=MAX_AUDIO_MESSAGE)
    await socket.prepare(request)
    account, turns = account_of(request), request.app[TURNS]
    try:
        turns.check_dictation(account)
    except Problem as problem:
        await socket.send_json(problem.as_dict())
        await socket.close()
        return socket
    dictation = Dictation(socket, request.app[ENGINE], place.inker, request.app[HARAKAT],
                          request.app[FIXER], place.own_words)
    turns.dictations[dictation] = Recording(account, request[SESSION] if ACCOUNTS in request.app else None)
    try:
        await dictation.run()
    finally:
        del turns.dictations[dictation]
        await socket.close()
    return socket


@routes.get("/api/abilities")
async def abilities(request):
    """What is installed, so that the page offers nothing that cannot work."""
    return web.json_response({"languages": request.app[ENGINE].languages(), "hands": request.app[METHOD].languages(),
                              "harakat": request.app[HARAKAT].installed(), "fixes": True,
                              "notice": request.app[ENGINE].notices()})


@routes.get("/api/words")
@personal
async def own_words(request, place):
    """The words that the user taught Murmurink."""
    return web.json_response({"words": place.own_words.words})


@routes.put("/api/words")
@personal
async def replace_own_words(request, place):
    """Take a new list in the place of the old one."""
    place.own_words.replace(await read_json(request))
    return web.json_response({"words": place.own_words.words})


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
@personal
async def list_handwritings(request, place):
    return web.json_response(place.handwritings.all())


@routes.patch("/api/handwritings/{id}")
@personal
async def rename_handwriting(request, place):
    name = (await read_json(request)).get("name")
    return web.json_response(place.handwritings.rename(request.match_info["id"], name))


@routes.delete("/api/handwritings/{id}")
@personal
async def delete_handwriting(request, place):
    place.handwritings.delete(request.match_info["id"])
    place.inker.forget(request.match_info["id"])
    return web.Response(status=204)


@routes.get("/api/handwritings/{id}/backup")
@personal
async def download_handwriting(request, place):
    """The person's own handwriting as a file, which the app can open."""
    folder = place.handwritings.path(request.match_info["id"])  # only saved ones, no previews
    await place.inker.open(folder.name)  # says so if it can no longer be read, instead of giving a useless file
    try:
        content = await asyncio.to_thread(pack, folder)
    except FileNotFoundError as error:
        raise Problem("not_found", 404) from error  # deleted meanwhile
    return backup_file(content)


@routes.get("/api/everything")
@personal
async def download_everything(request, place):
    """All handwritings and own words of the person as one file. The page that opens it says which cannot be read."""
    folders = [place.handwritings.path(one["id"]) for one in place.handwritings.all()]
    try:
        return backup_file(await asyncio.to_thread(pack_all, folders, place.own_words.words))
    except FileNotFoundError as error:
        raise Problem("not_found", 404) from error  # deleted meanwhile


def backup_file(content: bytes) -> web.Response:
    headers = {"Content-Disposition": 'attachment; filename="handwriting.murmurink"'}  # the page gives it its real name
    return web.Response(body=content, content_type="application/zip", headers=headers)


@routes.post("/api/handwritings/{id}/words")
@personal
async def draw_words(request, place):
    """Ink for a list of {"text", "seed"}. A word that cannot be drawn gives null."""
    words = (await read_json(request)).get("words")
    if not isinstance(words, list) or len(words) > MAX_WORDS or not all(map(is_word, words)):
        raise Problem("bad_request")
    inks = []
    await place.inker.open(request.match_info["id"])  # an empty list only gets it ready
    for word in words:
        try:
            inks.append(await place.inker.reference(request.match_info["id"], word["text"], word["seed"]))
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
@personal
async def ink_picture(request, place):
    seed = request.query.get("seed", "")
    if not (seed.isascii() and seed.isdigit() and len(seed) <= 3):
        raise Problem("bad_request")
    handwriting, inker = request.match_info["id"], place.inker
    ink = await inker.draw(handwriting, request.query.get("word", ""), int(seed))
    if request.query.get("revision", "") != inker.revisions[handwriting]:
        raise Problem("not_found", 404)  # an address from before a replacement must not bring the new ink
    # The same word, seed and revision always give the same ink, and ids are never used twice.
    # But the browser's cache may give it only to the same login, not to the next person at this computer.
    headers = {"Cache-Control": "private, max-age=31536000, immutable", "Vary": "Cookie"}
    return web.Response(body=ink.png, content_type="image/png", headers=headers)


@routes.post("/api/learn")
@personal
async def learn(request, place):
    """Read the form and start a job, unless somebody is dictating: both need the processor."""
    account, turns = account_of(request), request.app[TURNS]
    turns.check_learning(account)
    place.handwritings.check_room()
    if turns.uploads >= MAX_UPLOADS:
        raise Problem("too_many_uploads", 409)
    turns.uploads += 1
    try:
        async with asyncio.timeout(UPLOAD_SECONDS):
            files, texts, language = await read_form(request)
    except TimeoutError as error:
        raise Problem("upload_too_slow", 408) from error
    finally:
        turns.uploads -= 1
    if language not in request.app[METHOD].languages():
        raise Problem("bad_request")  # the page offers only what /api/abilities names
    turns.check_learning(account)  # somebody may have started during the upload
    return web.json_response(place.learning.start(files, texts, language).as_dict(), status=202)


@routes.get("/api/learn/{id}")
@personal
async def learning_progress(request, place):
    return web.json_response(place.learning.find(request.match_info["id"]).as_dict())


@routes.delete("/api/learn/{id}")
@personal
async def discard_learning(request, place):
    place.learning.find(request.match_info["id"])
    place.learning.discard()
    return web.Response(status=204)


@routes.post("/api/learn/{id}/save")
@personal
async def save_learned(request, place):
    name = (await read_json(request)).get("name")
    return web.json_response(await place.learning.save(request.match_info["id"], name), status=201)
