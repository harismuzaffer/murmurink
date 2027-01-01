"""The account routes, behind the app's real check of Host and Origin."""
import asyncio
import logging
import re
from pathlib import Path

import pytest
from aiohttp import DummyCookieJar, WSServerHandshakeError
from aiohttp.test_utils import make_mocked_request
from multidict import CIMultiDict

from murmurink.accounts import AccountProblem, passwords
from murmurink.accounts import web as routes
from murmurink.accounts.problems import MESSAGES
from murmurink.accounts.web import COOKIE, DEVICE_COOKIE, SlowWork, address_of

from account_tools import PASSWORD
from small_app import ENDED, small_app

SITE = "khatt.example"


class Browser:
    """Keeps cookies like a browser that came through Caddy, from an address of its own."""

    def __init__(self, client, address="203.0.113.5"):
        self.client = client
        self.cookies = {}
        self.headers = {"Host": SITE, "Origin": f"https://{SITE}", "X-Forwarded-For": address}

    async def ask(self, method, path, body=None, **headers):
        cookie = "; ".join(f"{name}={value}" for name, value in self.cookies.items())
        response = await self.client.request(method, path, json=body, allow_redirects=False,
                                             headers=self.headers | ({"Cookie": cookie} if cookie else {}) | headers)
        for name, morsel in response.cookies.items():
            if morsel["max-age"] == "0":
                self.cookies.pop(name, None)
            else:
                self.cookies[name] = morsel.value
        return response

    async def status(self, *given, **headers):
        return (await self.ask(*given, **headers)).status

    async def code(self, *given):
        response = await self.ask(*given)
        assert response.status >= 400
        return (await response.json())["code"]

    async def log_in(self, name, password=PASSWORD):
        return await self.ask("POST", "/api/login", {"name": name, "password": password})


@pytest.fixture
async def client(aiohttp_client, accounts):
    return await aiohttp_client(small_app(accounts, SITE), cookie_jar=DummyCookieJar())


@pytest.fixture
def browser(client):
    return Browser(client)


@pytest.fixture
async def owner(client, accounts):
    """A browser in which the owner is logged in."""
    browser = Browser(client, "203.0.113.1")
    token = accounts.invite(owner=True).token
    assert await browser.status("POST", "/api/invitation", {"token": token, "name": "Owner", "password": PASSWORD}) == 200
    return browser


@pytest.fixture
async def sara(client, accounts, owner):
    """A browser in which a member is logged in. `sara.id` is the account."""
    browser = Browser(client, "203.0.113.2")
    link = await (await owner.ask("POST", "/api/links", {"note": "Sara"})).json()
    token = link["address"].removeprefix("/login#invite=")
    answer = await browser.ask("POST", "/api/invitation", {"token": token, "name": "Sara", "password": PASSWORD})
    browser.id = (await answer.json())["account"]["id"]
    return browser


# What is open to whom

async def test_without_login_only_the_login_page_is_open(browser):
    assert await browser.status("GET", "/login") == 200
    assert await browser.status("GET", "/static/login.js") == 200
    assert await (await browser.ask("GET", "/api/account")).json() == {"account": None}
    start = await browser.ask("GET", "/")
    assert (start.status, start.headers["Location"]) == (302, "/login")
    assert await browser.status("GET", "/api/mine") == 401
    assert await browser.status("GET", "/no/such/page") == 401
    with pytest.raises(WSServerHandshakeError) as refused:
        await browser.client.ws_connect("/ws", headers=browser.headers)
    assert refused.value.status == 401


async def test_every_route_is_closed_unless_it_is_in_this_list(client, browser):
    """A new route that is open by mistake fails here."""
    open_routes = {"/login", "/api/account", "/api/login", "/api/logout", "/api/link", "/api/invitation", "/api/reset"}
    seen = set()
    for route in client.app.router.routes():
        path = route.resource.canonical.replace("{id}", "0123456789abcdef")
        if path.startswith("/static") or route.method == "HEAD":
            continue
        status = await browser.status(route.method, path, {} if route.method in ("POST", "PUT") else None)
        if path not in open_routes and path != "/":
            assert status == 401, path
        seen.add(path)
    assert open_routes < seen


async def test_a_member_cannot_do_what_the_owner_can(sara, owner):
    account = (await (await owner.ask("GET", "/api/account")).json())["account"]["id"]
    for method, path, body in [
        ("GET", "/api/accounts", None), ("POST", "/api/links", {"note": ""}), ("DELETE", "/api/links/x", None),
        ("POST", f"/api/accounts/{account}/reset", {"password": PASSWORD}),
        ("POST", f"/api/accounts/{account}/block", {"password": PASSWORD}),
        ("DELETE", f"/api/accounts/{account}/block", None),
        ("POST", f"/api/accounts/{account}/delete", {"password": PASSWORD}),
    ]:
        assert await sara.code(method, path, body) == "owner_only"


@pytest.mark.parametrize("headers", [{"Host": "evil.example"}, {"Origin": "https://evil.example"}, {"Origin": "null"},
                                     {"Origin": f"http://{SITE}"}])
async def test_other_websites_are_refused_first(sara, headers):
    assert await sara.status("POST", "/api/logout", **headers) == 403
    assert await sara.status("GET", "/api/mine", **headers) == 403
    assert await sara.status("GET", "/api/mine") == 200


async def test_forms_are_refused(browser):
    response = await browser.client.post("/api/login", data={"name": "a", "password": "b"}, headers=browser.headers)
    assert response.status == 400


@pytest.mark.parametrize("body", [b"", b"[]", b"null", b'{"name": "a"}', b'{"name": 1, "password": "b"}', b"\xff",
                                  b"[" * 10_000, b'{"name": "\\ud800", "password": "\\ud800"}', b'"' + b"x" * 20_000 + b'"'])
async def test_odd_requests(browser, body):
    headers = browser.headers | {"Content-Type": "application/json"}
    response = await browser.client.post("/api/login", data=body, headers=headers)
    assert response.status in (400, 403, 413)


# Cookies and secrets

async def test_cookies_are_locked_down(owner, accounts, client):
    answer = await Browser(client).log_in("Owner")
    for name in (COOKIE, DEVICE_COOKIE):
        cookie = answer.cookies[name]
        assert name.startswith("__Host-")
        assert cookie["secure"] and cookie["httponly"]
        assert (cookie["samesite"], cookie["path"], cookie["domain"]) == ("Strict", "/", "")
    assert answer.cookies[COOKIE]["max-age"] == str(30 * 24 * 60 * 60)
    assert answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["Referrer-Policy"] == "no-referrer"
    assert answer.cookies[COOKIE].value not in await answer.text()


async def test_nothing_secret_in_the_logs(client, accounts, owner, caplog):
    caplog.set_level(logging.DEBUG)
    invited = Browser(client)
    link = await (await owner.ask("POST", "/api/links", {"note": "Unmistakable note"})).json()
    token = link["address"].split("=")[1]
    await invited.ask("POST", "/api/link", {"token": token})
    await invited.ask("POST", "/api/invitation", {"token": token, "name": "Unmistakable", "password": "short"})
    await invited.ask("POST", "/api/invitation", {"token": token, "name": "Unmistakable", "password": PASSWORD})
    await invited.log_in("Unmistakable", "wrong password")
    await invited.log_in("Unmistakable")
    for secret in (token, "nmistakable", PASSWORD, "wrong password", *invited.cookies.values(), *owner.cookies.values()):
        assert secret not in caplog.text


# Logging in and out

async def test_log_in_and_out(sara, client):
    phone = Browser(client)
    assert (await phone.log_in("sara")).status == 200
    assert (await (await phone.ask("GET", "/api/mine")).json())["account"] == sara.id
    stolen = dict(phone.cookies)
    answer = await phone.ask("POST", "/api/logout")
    assert answer.headers["Clear-Site-Data"] == '"cache"'
    assert COOKIE not in phone.cookies and DEVICE_COOKIE in phone.cookies
    phone.cookies = stolen
    assert await phone.status("GET", "/api/mine") == 401, "the cookie alone must not be enough"
    assert await sara.status("GET", "/api/mine") == 200
    assert await phone.status("POST", "/api/logout") == 204


async def test_a_new_login_ends_the_one_before(sara, owner, accounts):
    before = dict(sara.cookies)
    assert (await sara.log_in("Owner")).status == 200
    sara.cookies = before
    assert await sara.status("GET", "/api/mine") == 401


async def test_same_answer_for_wrong_name_and_wrong_password(sara, browser):
    answers = [await browser.log_in(name, "wrong password") for name in ("Sara", "Nobody", "\u202e", "")]
    assert len({(answer.status, await answer.text()) for answer in answers}) == 1


async def test_sessions_and_log_out_everywhere(sara, client):
    phone = Browser(client)
    await phone.log_in("Sara")
    listed = (await (await phone.ask("GET", "/api/account/sessions")).json())["sessions"]
    assert sorted(one["current"] for one in listed) == [False, True]
    assert await phone.status("DELETE", "/api/account/sessions") == 204
    assert await phone.status("GET", "/api/mine") == 401
    assert await sara.status("GET", "/api/mine") == 401


async def test_change_password(sara, client):
    phone = Browser(client)
    await phone.log_in("Sara")
    body = {"old": PASSWORD, "new": "another password"}
    assert await phone.code("PUT", "/api/account/password", body | {"old": "wrong password"}) == "wrong_password"
    assert await phone.status("PUT", "/api/account/password", body) == 204
    assert await phone.status("GET", "/api/mine") == 200
    assert await sara.status("GET", "/api/mine") == 401
    assert (await sara.log_in("Sara", "another password")).status == 200


# Links

async def test_reset(sara, owner, client):
    assert await owner.code("POST", f"/api/accounts/{sara.id}/reset", {"password": "wrong password"}) == "wrong_password"
    link = await (await owner.ask("POST", f"/api/accounts/{sara.id}/reset", {"password": PASSWORD})).json()
    token = link["address"].removeprefix("/login#reset=")
    phone = Browser(client)
    assert await (await phone.ask("POST", "/api/link", {"token": token})).json() == {"kind": "reset", "name": "Sara"}
    assert await phone.status("POST", "/api/reset", {"token": token, "password": "another password"}) == 200
    assert await phone.status("GET", "/api/mine") == 200
    assert await sara.status("GET", "/api/mine") == 401
    assert await phone.code("POST", "/api/reset", {"token": token, "password": "a third password"}) == "bad_link"


async def test_one_link_opened_twice_at_once(client, accounts):
    token = accounts.invite().token
    answers = await asyncio.gather(*(Browser(client).ask("POST", "/api/invitation", {
        "token": token, "name": name, "password": PASSWORD}) for name in ("Sara", "Omar", "Noor")))
    assert sorted(answer.status for answer in answers) == [200, 410, 410]
    assert len(accounts.all()) == 1


async def test_the_owner_sees_and_withdraws_links(owner, client):
    link = await (await owner.ask("POST", "/api/links", {"note": "for Omar"})).json()
    listed = await (await owner.ask("GET", "/api/accounts")).json()
    assert [one["note"] for one in listed["links"]] == ["for Omar"]
    assert link["address"].split("=")[1] not in str(listed)
    assert await owner.status("DELETE", f"/api/links/{link['id']}") == 204
    token = link["address"].split("=")[1]
    assert await Browser(client).code("POST", "/api/link", {"token": token}) == "bad_link"


async def test_a_link_without_token_costs_no_hash(browser, monkeypatch):
    monkeypatch.setattr(passwords, "scrypt", lambda *given: pytest.fail("hashed"))
    body = {"token": "x", "name": "Sara", "password": PASSWORD}
    assert await browser.code("POST", "/api/invitation", body) == "bad_link"


# The owner and other accounts

async def test_blocking_and_unblocking(sara, owner):
    assert await owner.code("POST", f"/api/accounts/{sara.id}/block", {"password": "wrong password"}) == "wrong_password"
    assert await owner.status("POST", f"/api/accounts/{sara.id}/block", {"password": PASSWORD}) == 204
    assert await sara.status("GET", "/api/mine") == 401
    assert await sara.code("POST", "/api/login", {"name": "Sara", "password": PASSWORD}) == "blocked"
    assert await owner.status("DELETE", f"/api/accounts/{sara.id}/block") == 204
    assert (await sara.log_in("Sara")).status == 200


async def test_the_owner_cannot_lose_the_own_account(owner):
    account = (await (await owner.ask("GET", "/api/account")).json())["account"]["id"]
    for step in ("block", "delete"):
        assert await owner.code("POST", f"/api/accounts/{account}/{step}", {"password": PASSWORD}) == "own_account"
    assert await owner.code("POST", f"/api/accounts/{account}/reset", {"password": PASSWORD}) == "owner_link"
    assert await owner.code("POST", "/api/account/delete", {"password": PASSWORD}) == "last_owner"
    assert await owner.status("GET", "/api/mine") == 200


async def test_deleting_accounts(sara, owner, client, accounts):
    folder = accounts.folder(sara.id)
    (folder / "words.json").write_text("{}")
    assert await sara.code("POST", "/api/account/delete", {"password": "wrong password"}) == "wrong_password"
    client.app[ENDED].clear()
    assert await sara.status("POST", "/api/account/delete", {"password": PASSWORD}) == 204
    assert client.app[ENDED] == [(sara.id, [])], "the server must hear of it"
    assert not folder.exists()
    assert COOKIE not in sara.cookies
    assert await owner.code("POST", f"/api/accounts/{sara.id}/delete", {"password": PASSWORD}) == "no_account"
    assert await owner.code("POST", "/api/accounts/..%2f..%2fx/delete", {"password": PASSWORD}) == "no_account"


async def test_an_account_is_deleted_even_if_something_cannot_be_stopped(sara, owner, client, accounts, monkeypatch):
    async def fail(account):
        raise RuntimeError("stuck")

    folder = accounts.folder(sara.id)
    monkeypatch.setitem(client.app._state, routes.ENDED, fail)
    assert await owner.status("POST", f"/api/accounts/{sara.id}/delete", {"password": PASSWORD}) == 204
    assert not folder.exists()


# Limits

async def test_guessing_is_slowed_down(sara, browser):
    codes = [await browser.code("POST", "/api/login", {"name": "Sara", "password": f"wrong password {n}"}) for n in range(12)]
    assert codes == ["wrong_login"] * 10 + ["too_many_tries"] * 2
    answer = await browser.log_in("Sara")
    assert answer.status == 429 and (await answer.json())["seconds"] > 0


async def test_an_unknown_name_has_the_same_limit(browser):
    codes = [await browser.code("POST", "/api/login", {"name": "Nobody", "password": "wrong password"}) for _ in range(11)]
    assert codes == ["wrong_login"] * 10 + ["too_many_tries"]


async def test_strangers_cannot_lock_somebody_out(sara, client):
    """Guessing from many addresses, also from Sara's own one."""
    await sara.ask("POST", "/api/logout")
    for number in range(30):
        await Browser(client, f"198.51.100.{number}").log_in("Sara", "wrong password")
        await Browser(client, "203.0.113.2").log_in(f"Name {number}x", "wrong password")
    assert (await Browser(client, "192.0.2.1").log_in("Sara")).status == 429, "a new browser has to wait"
    assert (await sara.log_in("Sara")).status == 200, "a known one does not"


async def test_a_known_browser_cannot_guess_for_ever(sara):
    codes = [await sara.code("POST", "/api/login", {"name": "Sara", "password": "wrong password"}) for _ in range(12)]
    assert codes[-1] == "too_many_tries"


async def test_a_known_browser_has_no_extra_tries_for_other_names(sara, owner):
    codes = [await sara.code("POST", "/api/login", {"name": "Owner", "password": "wrong password"}) for _ in range(12)]
    assert codes[-1] == "too_many_tries"


async def test_many_guesses_at_once_get_no_extra_tries(sara, client):
    answers = await asyncio.gather(*(Browser(client, f"198.51.100.{n}").log_in("Sara", "wrong password") for n in range(40)))
    assert sum(answer.status == 403 for answer in answers) <= 10


async def test_a_stolen_session_cannot_guess_the_password(sara):
    codes = [await sara.code("POST", "/api/account/delete", {"password": "wrong password"}) for _ in range(12)]
    assert codes[-1] == "too_many_tries"


async def test_the_queue_is_short_and_known_browsers_pass(sara, client, monkeypatch):
    client.app[routes.SLOW].waiting = SlowWork.MAX_WAITING
    assert await Browser(client).code("POST", "/api/login", {"name": "Sara", "password": PASSWORD}) == "server_busy"
    assert (await sara.log_in("Sara")).status == 200
    assert client.app[routes.SLOW].waiting == SlowWork.MAX_WAITING


@pytest.mark.parametrize("remote, forwarded, expected", [
    ("127.0.0.1", ["203.0.113.9"], "203.0.113.9"),
    ("127.0.0.1", ["1.1.1.1, 203.0.113.9"], "203.0.113.9"),  # what the client itself sent comes first
    ("127.0.0.1", ["1.1.1.1", "203.0.113.9"], "203.0.113.9"),
    ("::1", ["2001:db8:1:2:3:4:5:6"], "2001:db8:1:2::/64"),
    ("::ffff:127.0.0.1", ["::ffff:203.0.113.9"], "203.0.113.9"),
    ("127.0.0.1", ["nonsense"], "unknown"),
    ("127.0.0.1", [], "127.0.0.1"),
    ("203.0.113.7", ["1.1.1.1"], "203.0.113.7"),  # not from this machine: the header is an invention
])
def test_whose_address_counts(remote, forwarded, expected):
    headers = CIMultiDict([("Host", SITE), *(("X-Forwarded-For", value) for value in forwarded)])
    request = make_mocked_request("GET", "/", headers=headers).clone(remote=remote)
    assert address_of(request) == expected


def test_messages_exist_for_every_code():
    """Codes are written out in the code, so a typing mistake would only show when the problem happens."""
    used = set()
    for file in Path(routes.__file__).parent.glob("*.py"):
        used |= set(re.findall(r'AccountProblem\("(\w+)"', file.read_text()))
    assert used == set(MESSAGES)
    with pytest.raises(KeyError):
        AccountProblem("no such code")
