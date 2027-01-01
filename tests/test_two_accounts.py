"""Two people on one server: on no route may one of them see, change or stop anything of the other."""
import asyncio
import io
import json
import logging
import time
import zipfile

import pytest
from aiohttp import DummyCookieJar, WSServerHandshakeError

from helpers import add_handwriting, picture, place
from murmurink.accounts import Accounts, passwords
from murmurink.accounts.web import COOKIE
from murmurink.handwriting import stand_in
from murmurink.server import app as server
from murmurink.server import turns
from murmurink.server.app import PLACES, TURNS, create_app, tidy
from murmurink.speech.stand_in import ScriptedEngine
from test_dictation import VOICE
from test_uploads import form

SITE = "khatt.example"
PASSWORD = "three green lamps"
WORDS = {"words": [{"text": "كلمة", "seed": 0}]}


class Person:
    """Somebody who is logged in, with a page of the app open."""

    def __init__(self, client, accounts, name, owner=False):
        self.client, self.accounts = client, accounts
        self.entry = accounts.join(accounts.invite(owner=owner).token, name, PASSWORD)
        self.id = self.entry.session.account.id
        self.folder = accounts.folder(self.id)
        self.use(self.entry.token)

    def use(self, token):
        self.headers = {"Host": SITE, "Origin": f"https://{SITE}", "Cookie": f"{COOKIE}={token}"}

    async def ask(self, method, path, **given):
        headers = self.headers | given.pop("headers", {})
        return await self.client.request(method, path, headers=headers, allow_redirects=False, **given)

    async def json(self, method, path, **given):
        return await (await self.ask(method, path, **given)).json()

    async def code(self, method, path, **given):
        response = await self.ask(method, path, **given)
        assert response.status >= 400
        return (await response.json())["code"]

    async def learn(self):
        """Learn a handwriting up to the preview; returns the id."""
        job = await self.json("POST", "/api/learn", data=form(picture()))
        assert "id" in job, job
        for _ in range(200):
            seen = await self.json("GET", f"/api/learn/{job['id']}")
            if seen["state"] != "learning":
                assert seen["state"] == "ready"
                return job["id"]
            await asyncio.sleep(0.02)
        raise AssertionError("learning never finished")

    async def add_handwriting(self, name="خطي"):
        one = await self.learn()
        assert (await self.ask("POST", f"/api/learn/{one}/save", json={"name": name})).status == 201
        return one

    async def speak(self, handwriting=None):
        """Start to dictate."""
        socket = await self.client.ws_connect("/ws/dictate", headers=self.headers)
        await socket.send_json({"type": "start", "handwriting": handwriting})
        return socket


@pytest.fixture
def accounts(data, monkeypatch):
    monkeypatch.setattr(passwords, "COST", 16)
    data.mkdir()
    return Accounts(data)


@pytest.fixture
async def shared(aiohttp_client, data, accounts):
    """The app with accounts. It closes them itself."""
    app = create_app(ScriptedEngine(), stand_in, data, SITE, accounts=accounts)
    return await aiohttp_client(app, cookie_jar=DummyCookieJar())


@pytest.fixture
def sara(shared, accounts):
    return Person(shared, accounts, "Sara", owner=True)


@pytest.fixture
def omar(shared, accounts):
    return Person(shared, accounts, "Omar")


# --- Every route

OPEN = {("GET", "/login"), ("GET", "/api/account"), ("POST", "/api/login"), ("POST", "/api/logout"), ("POST", "/api/link"),
        ("POST", "/api/invitation"), ("POST", "/api/reset")}
OWN_TESTS = {"/api/account/password", "/api/account/sessions", "/api/account/delete", "/api/accounts", "/api/links",
             "/api/links/{id}", "/api/accounts/{id}/reset", "/api/accounts/{id}/block", "/api/accounts/{id}/delete"}
BOTH_TRIED = {"/", "/ws/dictate", "/api/abilities", "/api/harakat", "/api/words", "/api/handwritings",
              "/api/handwritings/{id}", "/api/handwritings/{id}/backup", "/api/everything", "/api/handwritings/{id}/words", "/api/handwritings/{id}/ink.png",
              "/api/learn", "/api/learn/{id}", "/api/learn/{id}/save"}
NOBODYS = {"/engine-files/{file}", "/learning-files/{file}", "/service-worker.js"}  # the same programs for everybody, but only after the login


def all_routes(client):
    return {(route.method, route.resource.canonical) for route in client.app.router.routes()
            if route.method != "HEAD" and not route.resource.canonical.startswith("/static")}


def example(path):
    """The address of a route with something in the place of its names."""
    return path.replace("{id}", "0123456789ab").replace("{file}", "manifest.json")


async def test_every_route_is_closed_or_known_and_has_a_test_here(shared):
    """A new route fails this until somebody has thought about whose data it shows."""
    assert {path for _, path in all_routes(shared) - OPEN} == OWN_TESTS | BOTH_TRIED | NOBODYS
    headers = {"Host": SITE, "Origin": f"https://{SITE}"}
    for method, path in all_routes(shared) - OPEN:
        response = await shared.request(method, example(path), headers=headers, allow_redirects=False)
        assert response.status == (302 if path == "/" else 401), path
    with pytest.raises(WSServerHandshakeError) as refused:
        await shared.ws_connect("/ws/dictate", headers=headers)
    assert refused.value.status == 401


async def test_saved_handwritings(sara, omar, shared):
    one = await sara.add_handwriting()
    [ink] = await sara.json("POST", f"/api/handwritings/{one}/words", json=WORDS)
    assert (await sara.ask("GET", ink["src"])).status == 200
    before = {file: file.read_bytes() for file in sara.folder.rglob("*") if file.is_file()}

    assert await omar.json("GET", "/api/handwritings") == []
    assert await omar.code("GET", ink["src"]) == "not_found"
    assert await omar.code("POST", f"/api/handwritings/{one}/words", json=WORDS) == "not_found"
    assert await omar.code("POST", f"/api/handwritings/{one}/words", json={"words": []}) == "not_found"
    assert await omar.code("PATCH", f"/api/handwritings/{one}", json={"name": "mine"}) == "not_found"
    assert await omar.code("DELETE", f"/api/handwritings/{one}") == "not_found"
    unknown = await omar.json("DELETE", "/api/handwritings/0123456789ab")
    assert await omar.json("DELETE", f"/api/handwritings/{one}") == unknown, "it must look like one that does not exist"

    assert {file: file.read_bytes() for file in sara.folder.rglob("*") if file.is_file()} == before
    assert not list(omar.folder.glob("handwritings/*"))
    assert (await sara.ask("GET", ink["src"])).status == 200


async def test_only_the_owner_gets_the_file(sara, omar, shared):
    one = await sara.add_handwriting("Unmistakable")
    path = f"/api/handwritings/{one}/backup"
    answer = await sara.ask("GET", path)
    assert answer.status == 200 and answer.headers["Cache-Control"] == "no-store"
    assert answer.headers["Content-Disposition"].startswith("attachment")
    with zipfile.ZipFile(io.BytesIO(await answer.read())) as file:
        meta = json.loads(file.read("meta.json"))
        assert file.read("profile.json") == (sara.folder / "handwritings" / one / "profile.json").read_bytes()
    assert (meta["name"], meta["pages"], meta["format"]) == ("Unmistakable", 1, "khatt-handwriting")

    unknown = await omar.json("GET", "/api/handwritings/0123456789ab/backup")
    assert unknown["code"] == "not_found"
    assert await omar.json("GET", path) == unknown, "it must look like one that does not exist"
    assert await omar.code("GET", f"{path}?account={sara.id}") == "account_changed"
    assert await omar.code("GET", path, headers={"X-Khatt-Account": sara.id}) == "account_changed"
    nobody = {"Host": SITE, "Origin": f"https://{SITE}"}
    assert (await shared.get(path, headers=nobody)).status == 401
    for wrong in ("..", "..%2f..", "%2e%2e%2faccounts.db"):
        assert (await sara.ask("GET", f"/api/handwritings/{wrong}/backup")).status == 404
    await sara.ask("DELETE", f"/api/handwritings/{one}")
    assert await sara.code("GET", path) == "not_found"


async def test_everything_is_only_ones_own(sara, omar, shared):
    words = {"words": [{"text": "Unmistakable", "heard": ["Mistakable"]}]}
    one = await sara.add_handwriting("خطي")
    await sara.json("PUT", "/api/words", json=words)
    await omar.add_handwriting("Of Omar")
    answer = await sara.ask("GET", "/api/everything")
    assert answer.status == 200 and answer.headers["Cache-Control"] == "no-store"
    with zipfile.ZipFile(io.BytesIO(await answer.read())) as file:
        assert file.namelist() == ["meta.json", "words.json", "1/meta.json", "1/profile.json"]
        assert json.loads(file.read("meta.json")) == {"format": "khatt-everything", "version": 1}
        assert json.loads(file.read("words.json")) == words
        assert json.loads(file.read("1/meta.json"))["name"] == "خطي"
        assert file.read("1/profile.json") == (sara.folder / "handwritings" / one / "profile.json").read_bytes()
    with zipfile.ZipFile(io.BytesIO(await (await omar.ask("GET", "/api/everything")).read())) as file:
        assert json.loads(file.read("words.json")) == {"words": []}
    assert (await shared.get("/api/everything", headers={"Host": SITE, "Origin": f"https://{SITE}"})).status == 401


async def test_too_much_for_one_file(sara, monkeypatch):
    """Better no file than one that cannot be opened."""
    await sara.add_handwriting()
    monkeypatch.setattr("murmurink.server.backup.LARGEST", 10)
    assert await sara.code("GET", "/api/everything") == "too_much_to_save"


async def test_previews(sara, omar):
    one = await sara.learn()
    assert await sara.code("GET", f"/api/handwritings/{one}/backup") == "not_found", "it is not saved yet"
    [ink] = await sara.json("POST", f"/api/handwritings/{one}/words", json=WORDS)
    assert await omar.code("GET", f"/api/learn/{one}") == "preview_gone"
    assert await omar.code("DELETE", f"/api/learn/{one}") == "preview_gone"
    assert await omar.code("POST", f"/api/learn/{one}/save", json={"name": "mine"}) == "preview_gone"
    assert await omar.code("GET", ink["src"]) == "not_found"
    assert await omar.code("POST", f"/api/handwritings/{one}/words", json=WORDS) == "not_found"
    other = await omar.learn()  # and learning does not drop somebody else's preview
    assert (await sara.ask("POST", f"/api/learn/{one}/save", json={"name": "خطي"})).status == 201
    assert (await omar.ask("POST", f"/api/learn/{other}/save", json={"name": "خطي"})).status == 201
    assert [found["id"] for found in await sara.json("GET", "/api/handwritings")] == [one]
    assert [found["id"] for found in await omar.json("GET", "/api/handwritings")] == [other]


async def test_own_words(sara, omar):
    mine = {"words": [{"text": "Unmistakable", "heard": []}]}
    assert await sara.json("PUT", "/api/words", json=mine) == mine
    assert await omar.json("GET", "/api/words") == {"words": []}
    await omar.ask("PUT", "/api/words", json={"words": []})
    assert await sara.json("GET", "/api/words") == mine


async def test_a_dictation_gets_only_its_own_handwriting_and_words(sara, omar, shared):
    one = await sara.add_handwriting()
    await sara.ask("PUT", "/api/words", json={"words": [{"text": "Unmistakable", "heard": []}]})
    for person, has_ink in ((omar, False), (sara, True)):
        socket = await person.speak(one)
        [dictation] = shared.app[TURNS].dictations
        assert bool(dictation.own_words.words) == has_ink
        for _ in range(60):
            await socket.send_bytes(VOICE)
        await socket.send_json({"type": "stop"})
        words = {}
        async for message in socket:
            words |= {word["id"]: word["ink"] for word in message.json().get("words", [])}
        assert words and any(words.values()) == has_ink
        while shared.app[TURNS].dictations:
            await asyncio.sleep(0.01)


async def test_whose_page_it_is(sara, omar):
    for person, name, role in ((sara, "Sara", "owner"), (omar, "Omar", "member")):
        response = await person.ask("GET", "/")
        text = await response.text()
        assert f"&quot;name&quot;: &quot;{name}&quot;, &quot;role&quot;: &quot;{role}&quot;" in text and person.id in text
        assert response.headers["Cache-Control"] == "no-store"
        assert len(await person.json("GET", "/api/abilities")) == 5


async def test_what_browsers_may_keep(sara):
    one = await sara.add_handwriting()
    [ink] = await sara.json("POST", f"/api/handwritings/{one}/words", json=WORDS)
    picture = await sara.ask("GET", ink["src"])
    assert picture.headers["Vary"] == "Cookie" and "private" in picture.headers["Cache-Control"]
    for path in ("/api/handwritings", "/api/words", "/api/abilities", "/api/account"):
        assert (await sara.ask("GET", path)).headers["Cache-Control"] == "no-store"


async def test_a_page_of_somebody_who_was_logged_in_before(sara, omar):
    """Omar logs in in the browser in which a tab still shows Sara's page."""
    old_tab = {"X-Khatt-Account": sara.id}
    assert (await sara.ask("GET", "/api/words", headers=old_tab)).status == 200
    body = {"words": [{"text": "Sara's word", "heard": []}]}
    assert await omar.code("PUT", "/api/words", headers=old_tab, json=body) == "account_changed"
    assert await omar.code("POST", "/api/logout", headers=old_tab) == "account_changed"
    assert await omar.json("GET", "/api/words") == {"words": []}
    with pytest.raises(WSServerHandshakeError) as refused:
        await omar.client.ws_connect(f"/ws/dictate?account={sara.id}", headers=omar.headers)
    assert refused.value.status == 409


async def test_an_account_in_the_request_changes_nothing(sara, omar):
    await sara.ask("PUT", "/api/words", json={"words": [{"text": "Unmistakable", "heard": []}]})
    for path in (f"/api/words?account={omar.id}&id={sara.id}", f"/api/words?user={sara.id}"):
        assert await omar.json("GET", path) == {"words": []}


# --- Taking turns

async def test_one_dictation_at_a_time_with_the_right_words(sara, omar):
    socket = await sara.speak()
    await asyncio.sleep(0.05)
    other = await omar.speak()
    problem = await other.receive_json(timeout=5)
    assert problem["code"] == "busy_other" and "Sara" not in json.dumps(problem)
    assert (await (await sara.speak()).receive_json(timeout=5))["code"] == "busy"
    assert await omar.code("POST", "/api/learn", data=form(picture())) == "listening_other"
    assert await sara.code("POST", "/api/learn", data=form(picture())) == "listening_now"
    await socket.close()


async def test_a_job_never_stops_somebody_elses(sara, omar, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 1)
    job = await sara.json("POST", "/api/learn", data=form(picture()))
    assert await omar.code("POST", "/api/learn", data=form(picture())) == "learning_other"
    assert (await (await omar.speak()).receive_json(timeout=5))["code"] == "learning_other"
    assert (await (await sara.speak()).receive_json(timeout=5))["code"] == "learning_now"
    assert (await sara.json("GET", f"/api/learn/{job['id']}"))["state"] == "learning"
    again = await sara.json("POST", "/api/learn", data=form(picture()))  # one's own may be replaced
    assert await sara.code("GET", f"/api/learn/{job['id']}") == "preview_gone"
    assert (await sara.json("GET", f"/api/learn/{again['id']}"))["state"] == "learning"


async def test_two_uploads_at_the_same_moment(sara, omar, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 1)
    answers = await asyncio.gather(*(person.ask("POST", "/api/learn", data=form(picture())) for person in (sara, omar)))
    assert sorted(answer.status for answer in answers) == [202, 409]


async def test_only_so_many_learn_at_once_even_after_cancelling(sara, omar, monkeypatch):
    """A cancelled job still works for a moment; the next one waits for it."""
    working, most = [], []

    def learn(pages, texts, progress, language):
        working.append(1)
        most.append(len(working))
        try:
            time.sleep(0.3)  # does not notice that it was cancelled
            return stand_in.FontProfile(stand_in.FONTS[0])
        finally:
            working.pop()

    monkeypatch.setattr(stand_in, "learn", learn)
    job = await sara.json("POST", "/api/learn", data=form(picture()))
    await asyncio.sleep(0.1)
    await sara.ask("DELETE", f"/api/learn/{job['id']}")
    await omar.learn()
    assert most == [1, 1]


async def test_the_numbers_can_be_raised(sara, omar, monkeypatch):
    monkeypatch.setattr(turns, "MAX_SPEAKERS", 2)
    sockets = [await sara.speak(), await omar.speak()]
    for socket in sockets:
        for _ in range(20):
            await socket.send_bytes(VOICE)
        assert (await socket.receive_json(timeout=5))["type"] == "text"
        await socket.close()


async def test_somebody_who_says_nothing_loses_the_turn(sara, omar, shared, monkeypatch):
    socket = await sara.speak()
    await asyncio.sleep(0.05)
    await tidy(shared.app)
    assert not socket.closed
    monkeypatch.setattr(server, "QUIET_SECONDS", 0.01)
    await asyncio.sleep(0.05)
    await tidy(shared.app)
    assert (await socket.receive_json(timeout=5))["code"] == "too_quiet"
    await asyncio.sleep(0.05)
    assert not (await omar.speak()).closed


async def test_ten_handwritings_and_no_more(sara, omar, monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 0)
    for number in range(9):
        await sara.add_handwriting(f"خط {number}")
    waiting = await sara.learn()
    assert (await sara.ask("POST", f"/api/learn/{waiting}/save", json={"name": "خط"})).status == 201
    assert await sara.code("POST", "/api/learn", data=form(picture())) == "too_many_handwritings"
    await omar.add_handwriting()


async def test_places_of_people_who_are_away_are_forgotten_and_found_again(shared, accounts):
    people = [Person(shared, accounts, f"Person {letter}") for letter in "bcdfghkm"]
    one = await people[0].add_handwriting()
    for person in people[1:]:
        assert await person.json("GET", "/api/handwritings") == []
    assert people[0].id not in shared.app[PLACES].places
    assert len(shared.app[PLACES].places) == 6
    assert (await people[0].json("POST", f"/api/handwritings/{one}/words", json=WORDS))[0]


async def test_a_place_in_use_is_never_forgotten(shared, accounts):
    people = [Person(shared, accounts, f"Person {letter}") for letter in "bcdfghkm"]
    socket = await people[0].speak()
    await asyncio.sleep(0.05)
    before = place(shared, people[0].id)
    for person in people[1:]:
        await person.json("GET", "/api/words")
    assert place(shared, people[0].id) is before
    await socket.close()


# --- When a login or an account ends

async def test_logging_out_ends_the_dictation_and_the_preview(sara, omar, shared, accounts):
    preview = await sara.learn()
    socket = await sara.speak()
    await asyncio.sleep(0.05)
    assert (await sara.ask("POST", "/api/logout")).status == 204
    assert (await socket.receive_json(timeout=5))["code"] == "logged_out"
    assert (await socket.receive(timeout=5)).type.name.startswith("CLOS")
    sara.use(accounts.log_in("Sara", PASSWORD).token)
    assert await sara.code("GET", f"/api/learn/{preview}") == "preview_gone"


async def test_logging_out_on_one_device_leaves_the_other_alone(sara, accounts):
    phone = accounts.log_in("Sara", PASSWORD).token
    laptop = dict(sara.headers)
    preview = await sara.learn()
    socket = await sara.speak()
    await asyncio.sleep(0.05)
    sara.use(phone)
    assert (await sara.ask("POST", "/api/logout")).status == 204
    sara.headers = laptop
    assert (await sara.ask("GET", f"/api/learn/{preview}")).status == 200
    for _ in range(20):
        await socket.send_bytes(VOICE)
    assert (await socket.receive_json(timeout=5))["type"] == "text"
    await socket.close()


async def test_a_dictation_ends_with_its_session(sara, shared, accounts):
    socket = await sara.speak()
    await asyncio.sleep(0.05)
    real = accounts.clock
    accounts.clock = lambda: real() + 31 * 24 * 60 * 60
    await tidy(shared.app)
    assert (await socket.receive_json(timeout=5))["code"] == "logged_out"


async def test_blocking_stops_a_dictation(sara, omar):
    socket = await omar.speak()
    await asyncio.sleep(0.05)
    assert (await sara.ask("POST", f"/api/accounts/{omar.id}/block", json={"password": PASSWORD})).status == 204
    assert (await socket.receive_json(timeout=5))["code"] == "logged_out"


async def test_deleting_an_account_while_it_dictates_or_learns(sara, omar, shared, monkeypatch):
    one = await omar.add_handwriting()
    kept = await sara.add_handwriting()
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 3)
    await omar.json("POST", "/api/learn", data=form(picture()))
    assert (await omar.ask("POST", "/api/account/delete", json={"password": PASSWORD})).status == 204
    assert not omar.folder.exists()
    assert omar.id not in shared.app[PLACES].places
    assert shared.app[PLACES].learners() == []
    assert await omar.code("GET", "/api/handwritings") == "not_logged_in"
    await asyncio.sleep(0.2)
    assert not omar.folder.exists(), "nothing may write it again"
    assert [found["id"] for found in await sara.json("GET", "/api/handwritings")] == [kept] != [one]


async def test_a_save_that_is_under_way_does_not_bring_the_folder_back(omar, sara, shared):
    preview = await omar.learn()
    shared.app[PLACES].drawing.submit(time.sleep, 0.4)
    saving = asyncio.create_task(omar.ask("POST", f"/api/learn/{preview}/save", json={"name": "خطي"}))
    await asyncio.sleep(0.1)
    assert (await sara.ask("POST", f"/api/accounts/{omar.id}/delete", json={"password": PASSWORD})).status == 204
    await saving
    assert not omar.folder.exists()


async def test_nothing_personal_in_the_logs(sara, omar, caplog):
    caplog.set_level(logging.DEBUG)
    one = await sara.add_handwriting("Unmistakable name")
    await sara.ask("PUT", "/api/words", json={"words": [{"text": "Unmistakable", "heard": []}]})
    socket = await sara.speak(one)
    for _ in range(20):
        await socket.send_bytes(VOICE)
    await socket.receive_json(timeout=5)
    await sara.ask("POST", "/api/logout")
    for secret in ("nmistakable", "Sara", PASSWORD, sara.entry.token):
        assert secret not in caplog.text


# --- Without accounts

@pytest.mark.parametrize("site", ["", SITE])
async def test_without_accounts_there_is_no_trace_of_them(aiohttp_client, data, site):
    """On a laptop, and on a server that has only the shared password of its proxy."""
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data, site))
    headers = {"Host": site, "Origin": f"https://{site}"} if site else {"Origin": str(client.make_url("/")).rstrip("/")}
    page = await client.get("/", headers=headers)
    assert page.status == 200 and 'name="khatt-account" content=""' in await page.text()
    assert "Set-Cookie" not in page.headers
    login = {path for _, path in OPEN} | OWN_TESTS
    assert not login & {path for _, path in all_routes(client)}
    for path in login:
        for method in ("GET", "POST", "PUT", "DELETE"):
            answer = await client.request(method, example(path), headers=headers, json={})
            assert answer.status == 404, (method, path)
    assert {file.name for file in data.iterdir()} == {".gitignore", "handwritings"}, "no database is made"


async def test_accounts_that_are_switched_off_again_do_not_matter(aiohttp_client, data):
    """Not even a damaged database keeps Murmurink from starting."""
    data.mkdir()
    (data / "accounts.db").write_bytes(b"damaged")
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data))
    assert (await client.get("/api/handwritings")).status == 200
    assert (data / "accounts.db").read_bytes() == b"damaged"


async def test_without_accounts_there_is_no_limit_on_handwritings_and_no_quiet_limit(client, monkeypatch):
    monkeypatch.setattr(server, "MAX_HANDWRITINGS", 1)
    monkeypatch.setattr(server, "QUIET_SECONDS", 0.01)
    for _ in range(3):
        await add_handwriting(client)
    socket = await client.ws_connect("/ws/dictate", headers={"Origin": str(client.make_url("/")).rstrip("/")})
    await socket.send_json({"type": "start", "handwriting": None})
    await asyncio.sleep(0.1)
    await tidy(client.app)
    for _ in range(20):
        await socket.send_bytes(VOICE)
    assert (await socket.receive_json(timeout=5))["type"] == "text"
    await socket.close()


async def test_old_data_is_shown_to_nobody(sara, omar, data):
    """Until the command `adopt` has brought it into an account."""
    old = data / "handwritings" / "0123456789ab"
    old.mkdir(parents=True)
    (old / "meta.json").write_text('{"name": "old", "created": 1, "texts": ["x"]}')
    for person in (sara, omar):
        assert await person.json("GET", "/api/handwritings") == []
        assert await person.code("POST", "/api/handwritings/0123456789ab/words", json=WORDS) == "not_found"
