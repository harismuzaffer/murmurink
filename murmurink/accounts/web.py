"""Routes for accounts, and the check of the login for every request. murmurink/server/app.py connects them:

    accounts = Accounts(data)
    connect(app, accounts, ended)      after the app has its own middlewares, `guard` first

From then on everything needs a login, except the static files and what is marked `@public` here. A handler
gets its account from `request[SESSION].account`, never from anything else in the request.

`await ended(account_id)` is called after sessions of an account ended, and before the files of a closed
account are deleted. The server then stops what was opened with a session that is no longer in
`accounts.sessions(account_id)`, and for a closed account everything (`accounts.get` raises "no_account").

`guard` in murmurink/server/app.py stays in front: it refuses requests that another website made. The login cookies
are SameSite=Strict besides, and every change needs a JSON body or a method that no form can send.
"""
import asyncio
import ipaddress
import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from aiohttp import web

from murmurink.accounts.limits import Limit, take_all
from murmurink.accounts.names import name_key
from murmurink.accounts.problems import AccountProblem
from murmurink.accounts.store import DAY, DEVICE_DAYS, Account, Accounts, Entry, Link, Session
from murmurink.server.harakat import step_back

log = logging.getLogger(__name__)

PAGE = Path(__file__).resolve().parents[2] / "web" / "login.html"
# __Host-: the browser takes such a cookie only over HTTPS, from this very site and for all of it.
COOKIE = "__Host-khatt"
DEVICE_COOKIE = "__Host-khatt-device"
MAX_BODY = 16 * 1024
PAGE_HEADER = "X-Khatt-Account"  # the account that a page was opened for; a WebSocket says it as ?account=
SESSION = web.RequestKey("session", Session)  # None on a public route without a login

Ended = Callable[[str], Awaitable[None]]


class Tries:
    """The limits. A browser that is known to an account has its own tries: guessing by strangers, even from the
    same address, does not use them up."""

    def __init__(self):
        self.address = Limit(20, 60)
        self.name = Limit(10, 120)  # 720 guesses a day for a name, from all strangers together
        self.device = Limit(10, 60)
        self.account = Limit(10, 60)  # asking for the password again
        self.link = Limit(30, 20)


class SlowWork:
    """Hashes passwords on one thread of its own, with a short queue."""

    MAX_WAITING = 6  # about 5 seconds on the server
    MAX_KNOWN = 12  # known browsers and logged-in people still get in when strangers fill the queue

    def __init__(self):
        self.thread = ThreadPoolExecutor(1, thread_name_prefix="passwords", initializer=step_back)
        self.waiting = 0

    async def run(self, is_known: bool, work: Callable, *given):
        if self.waiting >= (self.MAX_KNOWN if is_known else self.MAX_WAITING):
            raise AccountProblem("server_busy", 503)
        self.waiting += 1
        job = asyncio.get_running_loop().run_in_executor(self.thread, work, *given)
        job.add_done_callback(self.count_down)
        return await asyncio.shield(job)  # it goes on when the browser leaves, so it must keep its place

    def count_down(self, job: asyncio.Future) -> None:
        self.waiting -= 1
        if not job.cancelled():
            job.exception()  # looked at here in case nobody waits any more


ACCOUNTS = web.AppKey("accounts", Accounts)
ENDED = web.AppKey("ended", object)
TRIES = web.AppKey("tries", Tries)
SLOW = web.AppKey("slow_work", SlowWork)

routes = web.RouteTableDef()
public_handlers = set()  # of this module only: the app itself has nothing that is open to everybody


def public(handler):
    """Mark a route that works without a login."""
    public_handlers.add(handler)
    return handler


def connect(app: web.Application, accounts: Accounts, ended: Ended) -> None:
    """Add the routes and the login check to an app. Finishes removals that a crash interrupted."""
    accounts.finish_removals()
    app[ACCOUNTS] = accounts
    app[ENDED] = ended
    app[TRIES] = Tries()
    app[SLOW] = SlowWork()
    app.middlewares.extend([explain_account_problems, find_account])
    app.add_routes(routes)
    app.on_cleanup.append(close)


async def close(app: web.Application) -> None:
    app[SLOW].thread.shutdown(cancel_futures=True)
    app[ACCOUNTS].close()


# For every request

@web.middleware
async def explain_account_problems(request: web.Request, handler):
    """Turn problems into JSON that the page can show."""
    try:
        return await handler(request)
    except AccountProblem as problem:
        if problem.code == "not_logged_in" and request.path == "/":
            answer = web.HTTPFound("/login")
            answer.headers["Cache-Control"] = "no-store"
            raise answer
        return answer_json(problem.as_dict(), problem.status)
    except sqlite3.Error:
        log.exception("The list of accounts could not be used")
        return answer_json(AccountProblem("storage_failed").as_dict(), 500)


@web.middleware
async def find_account(request: web.Request, handler):
    """Let nobody in without a login, except to what is marked as public. New routes are closed by default."""
    request[SESSION] = request.app[ACCOUNTS].find_session(request.cookies.get(COOKIE, ""))
    session = request[SESSION]
    if session is None and not is_public(request):
        raise AccountProblem("not_logged_in", 401)
    # A page that was opened before somebody else logged in, in another tab, must not mix the two.
    whose_page = request.headers.get(PAGE_HEADER) or request.query.get("account")
    if session and whose_page and whose_page != session.account.id:
        raise AccountProblem("account_changed", 409)
    return await handler(request)


def is_public(request: web.Request) -> bool:
    route = request.match_info.route
    return route.handler in public_handlers or isinstance(route.resource, web.StaticResource)


def owner_only(handler):
    """Refuse everybody but an owner."""
    async def check(request):
        if not request[SESSION].account.is_owner:
            raise AccountProblem("owner_only", 403)
        return await handler(request)
    return check


# Logging in and out

@routes.get("/login")
@public
async def login_page(request):
    """Log in, accept an invitation or set a new password; login.js reads from the address which one."""
    return web.FileResponse(PAGE)


@routes.get("/api/account")
@public
async def who_am_i(request):
    """The account of this browser, or null."""
    session = request[SESSION]
    return answer_json({"account": describe(session.account) if session else None})


@routes.post("/api/login")
@public
async def log_in(request):
    """{"name", "password"}: start a session."""
    name, password = await read_texts(request, "name", "password")
    accounts, tries = request.app[ACCOUNTS], request.app[TRIES]
    device = request.cookies.get(DEVICE_COOKIE, "")
    is_known = accounts.knows_device(name, device)
    if is_known:
        used = [(tries.device, device)]
    else:
        used = [(tries.address, address_of(request)), (tries.name, name_key(name))]
    entry = await guess(request, used, is_known, accounts.log_in, name, password)
    return await let_in(request, entry)


@routes.post("/api/logout")
@public  # so that it also works, and removes the cookie, when the session has just ended
async def log_out(request):
    """End this browser's session."""
    await end_old_session(request)
    answer = web.Response(status=204)
    forget_cookie(answer)
    return answer


@routes.post("/api/link")
@public
async def look_at_link(request):
    """{"token"}: what a link is for, before anything is typed. The token is in the body, because addresses end up in logs."""
    token, = await read_texts(request, "token")
    link = request.app[ACCOUNTS].read_link(token)
    return answer_json({"kind": link.kind, "name": link.name})


@routes.post("/api/invitation")
@public
async def accept_invitation(request):
    """{"token", "name", "password"}: make an account and log in."""
    token, name, password = await read_texts(request, "token", "name", "password")
    return await use_link(request, request.app[ACCOUNTS].join, token, name, password)


@routes.post("/api/reset")
@public
async def reset_password(request):
    """{"token", "password"}: set a new password and log in."""
    token, password = await read_texts(request, "token", "password")
    return await use_link(request, request.app[ACCOUNTS].reset, token, password)


async def use_link(request, work: Callable, token: str, *given) -> web.Response:
    """Tokens cannot be guessed; the limit is there because an invitation also tells which names are taken."""
    request.app[ACCOUNTS].read_link(token)  # nobody without a link gets a place in the queue
    take_all((request.app[TRIES].link, address_of(request)))
    entry = await request.app[SLOW].run(True, work, token, *given)
    return await let_in(request, entry)


async def let_in(request, entry: Entry) -> web.Response:
    """Give the browser its new session. The one it had ends, whoever's it was."""
    await end_old_session(request)
    await stop_ended(request, entry.session.account.id)  # a new password has ended other sessions
    answer = answer_json({"account": describe(entry.session.account)})
    set_cookie(answer, COOKIE, entry.token, entry.session.expires - entry.session.created)
    set_cookie(answer, DEVICE_COOKIE, entry.device, DEVICE_DAYS * DAY)
    return answer


async def end_old_session(request) -> None:
    old = request[SESSION]
    if old:
        await asyncio.to_thread(request.app[ACCOUNTS].log_out, old.id)
        await stop_ended(request, old.account.id)


# One's own account

@routes.put("/api/account/password")
async def change_password(request):
    """{"old", "new"}: all other sessions end."""
    old, new = await read_texts(request, "old", "new")
    session, accounts = request[SESSION], request.app[ACCOUNTS]
    device = await guess(request, confirming(request), True, accounts.change_password, session, old, new)
    await stop_ended(request, session.account.id)
    answer = web.Response(status=204)
    set_cookie(answer, DEVICE_COOKIE, device, DEVICE_DAYS * DAY)
    return answer


@routes.get("/api/account/sessions")
async def list_sessions(request):
    """Where this account is logged in, newest first."""
    current = request[SESSION]
    sessions = request.app[ACCOUNTS].sessions(current.account.id)
    return answer_json({"sessions": [{"created": one["created"], "expires": one["expires"],
                                      "current": one["id"] == current.id} for one in sessions]})


@routes.delete("/api/account/sessions")
async def log_out_everywhere(request):
    """End all sessions of this account, also this one."""
    account = request[SESSION].account.id
    await asyncio.to_thread(request.app[ACCOUNTS].log_out_everywhere, account)
    await stop_ended(request, account)
    answer = web.Response(status=204)
    forget_cookie(answer)
    return answer


@routes.post("/api/account/delete")
async def delete_own_account(request):
    """{"password"}: delete this account with everything in it."""
    await confirm(request)
    await remove(request, request[SESSION].account.id)
    answer = web.Response(status=204)
    forget_cookie(answer)
    return answer


# For the owner. What gives or takes away access to an account needs the password again: a stolen session is not enough.

@routes.get("/api/accounts")
@owner_only
async def list_accounts(request):
    """All accounts and open links: names and dates only, nothing of what is in the accounts."""
    accounts = request.app[ACCOUNTS]
    return answer_json({"accounts": [describe(one) for one in accounts.all()],
                        "links": [describe_link(link) for link in accounts.open_links()]})


@routes.post("/api/links")
@owner_only
async def invite(request):
    """{"note"}: a new invitation. Its address is in this answer only."""
    note, = await read_texts(request, "note")
    link = await asyncio.to_thread(request.app[ACCOUNTS].invite, request[SESSION].account.id, False, note)
    return answer_json(describe_link(link) | {"address": link.address}, 201)


@routes.delete("/api/links/{id}")
@owner_only
async def withdraw_link(request):
    """Make an open link useless."""
    await asyncio.to_thread(request.app[ACCOUNTS].withdraw, request.match_info["id"])
    return web.Response(status=204)


@routes.post("/api/accounts/{id}/reset")
@owner_only
async def make_reset_link(request):
    """{"password"}: a link to a new password for a member."""
    accounts, account = request.app[ACCOUNTS], request.match_info["id"]
    if accounts.get(account).is_owner:
        raise AccountProblem("owner_link", 403)
    await confirm(request)
    link = await asyncio.to_thread(accounts.reset_link, account, request[SESSION].account.id)
    return answer_json(describe_link(link) | {"address": link.address}, 201)


@routes.post("/api/accounts/{id}/block")
@owner_only
async def block_account(request):
    """{"password"}: end all sessions of an account and let nobody in."""
    account = other_account(request)
    await confirm(request)
    await asyncio.to_thread(request.app[ACCOUNTS].block, account)
    await stop_ended(request, account)
    return web.Response(status=204)


@routes.delete("/api/accounts/{id}/block")
@owner_only
async def unblock_account(request):
    """Let the account in again."""
    await asyncio.to_thread(request.app[ACCOUNTS].unblock, request.match_info["id"])
    return web.Response(status=204)


@routes.post("/api/accounts/{id}/delete")
@owner_only
async def delete_account(request):
    """{"password"}: delete somebody's account with everything in it."""
    account = other_account(request)
    await confirm(request)
    await remove(request, account)
    return web.Response(status=204)


def other_account(request) -> str:
    """The id in the address, unless it is the owner's own."""
    account = request.app[ACCOUNTS].get(request.match_info["id"])
    if account.id == request[SESSION].account.id:
        raise AccountProblem("own_account", 409)
    return account.id


async def remove(request, account: str) -> None:
    """Close the account, stop what the server does for it, then delete its files."""
    accounts = request.app[ACCOUNTS]
    await asyncio.to_thread(accounts.close_account, account)
    await stop_ended(request, account)
    await asyncio.to_thread(accounts.remove_files, account)


async def stop_ended(request, account: str) -> None:
    """Let the server stop what belongs to sessions that are over. They are over whether or not this works."""
    try:
        await request.app[ENDED](account)
    except Exception:
        log.exception("Not everything of the account %s could be stopped", account)


# Passwords and limits

async def confirm(request) -> None:
    """Ask for the password of the logged-in person again, from {"password"}."""
    password, = await read_texts(request, "password")
    await guess(request, confirming(request), True, request.app[ACCOUNTS].check_password,
                request[SESSION].account.id, password)


def confirming(request) -> list[tuple]:
    return [(request.app[TRIES].account, request[SESSION].account.id)]


async def guess(request, used: list[tuple], is_known: bool, work: Callable, *given):
    """Do something that checks a password. Only wrong passwords use up tries."""
    take_all(*used)
    try:
        result = await request.app[SLOW].run(is_known, work, *given)
    except AccountProblem as problem:
        if problem.code not in ("wrong_login", "wrong_password"):
            give_back(used)
        raise
    give_back(used)
    return result


def give_back(used: list[tuple]) -> None:
    for limit, key in used:
        limit.give_back(key)


def address_of(request: web.Request) -> str:
    """Where a request comes from, as far as the limits care.

    Behind Caddy on this machine that is the last address in X-Forwarded-For, which Caddy writes itself. From
    anywhere else the header is somebody's invention.
    """
    address = read_address(request.remote or "")
    forwarded = request.headers.getall("X-Forwarded-For", [])
    if address and address.is_loopback and forwarded:
        address = read_address(forwarded[-1].split(",")[-1].strip())
    if address is None:
        return "unknown"
    if address.version == 6:  # one connection has at least 2^64 of these to choose from
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def read_address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


# Requests and answers

async def read_texts(request: web.Request, *names: str) -> list[str]:
    """These fields of the JSON body; all must be text."""
    if request.content_type != "application/json":
        raise AccountProblem("bad_request")
    body = bytearray()
    async for part in request.content.iter_any():
        body += part
        if len(body) > MAX_BODY:
            raise AccountProblem("bad_request", 413)
    try:
        content = json.loads(body)
    except (ValueError, RecursionError) as error:
        raise AccountProblem("bad_request") from error
    values = [content.get(name) for name in names] if isinstance(content, dict) else [None]
    if not all(isinstance(value, str) for value in values):
        raise AccountProblem("bad_request")
    return values


def answer_json(content: dict, status: int = 200) -> web.Response:
    """An answer that no browser or proxy may keep."""
    return web.json_response(content, status=status, headers={"Cache-Control": "no-store"})


def describe(account: Account) -> dict:
    return {"id": account.id, "name": account.name, "role": account.role, "created": account.created,
            "blocked": account.blocked}


def describe_link(link: Link) -> dict:
    return {"id": link.id, "kind": link.kind, "name": link.name, "role": link.role, "note": link.note,
            "created": link.created, "expires": link.expires}


def set_cookie(answer: web.Response, name: str, value: str, seconds: float) -> None:
    """Only the server reads these cookies, and no other website can make a browser send them."""
    answer.set_cookie(name, value, max_age=int(seconds), path="/", secure=True, httponly=True, samesite="Strict")


def forget_cookie(answer: web.Response) -> None:
    """Remove the session from the browser, and from its cache the ink that belongs to it."""
    set_cookie(answer, COOKIE, "", 0)
    answer.headers["Clear-Site-Data"] = '"cache"'
