"""The server that only hands out files: `python -m murmurink --on-device`."""
import hashlib
import json
import re
import sys

import pytest
from aiohttp import WSServerHandshakeError

from murmurink import __main__, parts
from murmurink.server import app as server
from murmurink.server import on_device


@pytest.fixture
async def client(aiohttp_client):
    client = await aiohttp_client(on_device.create_app())
    client.session.headers["Origin"] = f"http://{client.host}:{client.port}"
    return client


async def kept(client) -> dict:
    """The list that the service worker gets."""
    text = await (await client.get("/service-worker.js")).text()
    return json.loads(re.match(r"const PAGE = (.*);\n", text)[1])


async def test_the_page_says_who_does_the_work(client):
    assert on_device.BROWSER_DOES_IT in await (await client.get("/")).text()


async def test_the_usual_app_is_as_before(aiohttp_client, data):
    from murmurink.handwriting import stand_in
    from murmurink.speech.stand_in import ScriptedEngine
    client = await aiohttp_client(server.create_app(ScriptedEngine(), stand_in, data))
    page = await client.get("/")
    assert on_device.SERVER_DOES_IT in await page.text()
    assert "Cross-Origin-Embedder-Policy" not in page.headers and "wasm" not in page.headers["Content-Security-Policy"]
    worker = await (await client.get("/service-worker.js")).text()
    assert "unregister" in worker and "PAGE" not in worker


async def test_nothing_takes_anything(client):
    """There is no address that would receive sound, text, a photo or a handwriting."""
    routes = {(route.method, route.resource.canonical) for route in client.app.router.routes()}
    assert {method for method, _ in routes} == {"GET", "HEAD"}
    assert {path for _, path in routes} == {"/", "/static", "/service-worker.js", "/engine-files/{file}", "/learning-files/{file}"}
    for path in ("/api/learn", "/api/words", "/api/handwritings", "/", "/static/app.js"):
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert (await client.request(method, path, data=b"x")).status in (403, 404, 405), (method, path)
    with pytest.raises(WSServerHandshakeError):
        await client.ws_connect("/ws/dictate")


async def test_other_sites_are_refused(client):
    assert (await client.get("/", headers={"Host": "evil.example"})).status == 403
    assert (await client.get("/", headers={"Origin": "https://evil.example"})).status == 403


@pytest.mark.parametrize("path", ["/", "/static/app.js", "/static/engine/speech-worker.js", "/service-worker.js"])
async def test_headers(client, path):
    headers = (await client.get(path)).headers
    assert headers["Cross-Origin-Opener-Policy"] == "same-origin" and headers["Cross-Origin-Embedder-Policy"] == "require-corp"
    policy = headers["Content-Security-Policy"]
    assert "default-src 'self'" in policy and "script-src 'self' 'wasm-unsafe-eval'" in policy and "connect-src" not in policy
    assert headers["Cache-Control"] == "no-cache"


async def test_parts_of_models_may_be_kept_for_good(client, tmp_path, monkeypatch):
    monkeypatch.setattr(server, "ENGINE_FILES", tmp_path)
    (tmp_path / "ar.0.abc.gz").write_bytes(b"\x1f\x8bpart")
    (tmp_path / "manifest.json").write_text("{}")
    assert "immutable" in (await client.get("/engine-files/ar.0.abc.gz", auto_decompress=False)).headers["Cache-Control"]
    assert (await client.get("/engine-files/manifest.json")).headers["Cache-Control"] == "no-cache"
    assert (await client.get("/engine-files/ar.1.abc.gz")).headers["Cache-Control"] == "no-cache"  # 404: it may come later


async def test_every_kept_file_is_there_with_its_checksum(client):
    page = await kept(client)
    assert len(page["files"]) > 80
    for address, checksum in page["files"].items():
        response = await client.get(address)
        assert response.status == 200, address
        assert hashlib.sha256(await response.read()).hexdigest() == checksum, address
    left_out = [address for address in page["files"] if re.search("native|login|samples|test-|gpu", address)]
    assert left_out == []


async def test_a_change_of_any_file_is_a_new_version(client, tmp_path, monkeypatch):
    before = await kept(client)
    assert (await kept(client))["version"] == before["version"]
    monkeypatch.setattr(server, "ENGINE_FILES", tmp_path)
    (tmp_path / "manifest.json").write_text("{}")
    after = await kept(client)
    assert after["version"] != before["version"]
    monkeypatch.setattr(on_device, "HEADERS", {"X": "y"})
    assert (await kept(client))["version"] != after["version"]


def test_it_starts_without_the_models_of_the_server(monkeypatch):
    monkeypatch.setattr(parts, "SpeechEngine", lambda: pytest.fail("loaded the speech model"))
    monkeypatch.setattr(sys, "argv", ["murmurink", "--port", "0", "--on-device"])
    served = []
    monkeypatch.setattr(__main__.web, "run_app", lambda app, **_: served.append(app))
    __main__.main()
    assert len(served) == 1 and server.PLACES not in served[0]


def test_not_together_with_accounts(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["murmurink", "--on-device", "--accounts"])
    with pytest.raises(SystemExit):
        __main__.main()
    assert "leave out --accounts" in capsys.readouterr().err
