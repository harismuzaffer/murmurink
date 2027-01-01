"""Only the app's own page may talk to the server."""
import pytest
from aiohttp import WSServerHandshakeError
from yarl import URL

from murmurink.handwriting import stand_in
from murmurink.server.app import create_app
from murmurink.speech.stand_in import ScriptedEngine


@pytest.mark.parametrize("host", ["evil.example", "evil.example:8765", "127.0.0.1.evil.example", "192.168.1.5:8765",
                                  "127.0.0.1@evil.example", "[bad", ""])
async def test_other_host_is_refused(client, host):
    response = await client.get("/", headers={"Host": host})
    assert response.status == 403


async def test_localhost_name_is_accepted(client):
    host = f"localhost:{client.port}"
    response = await client.get("/", headers={"Host": host, "Origin": f"http://{host}"})
    assert response.status == 200


@pytest.mark.parametrize("origin", ["http://evil.example", "null", "http://127.0.0.1:1", "http://localhost",
                                    "https://127.0.0.1", ""])
async def test_other_origin_is_refused_everywhere(client, origin):
    headers = {"Origin": origin}
    assert (await client.get("/api/handwritings", headers=headers)).status == 403
    assert (await client.delete("/api/handwritings/0123456789ab", headers=headers)).status == 403
    with pytest.raises(WSServerHandshakeError) as refused:
        await client.ws_connect("/ws/dictate", headers=headers)
    assert refused.value.status == 403


async def test_missing_origin(client):
    """Fine for opening the page, refused for anything that changes data or listens."""
    del client.session.headers["Origin"]
    assert (await client.get("/")).status == 200
    assert (await client.post("/api/learn")).status == 403
    with pytest.raises(WSServerHandshakeError):
        await client.ws_connect("/ws/dictate")


async def test_security_headers(client):
    response = await client.get("/")
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize("path", ["/static/../pyproject.toml", "/static/%2e%2e/pyproject.toml",
                                  "/static/..%2fpyproject.toml", "/static//etc/passwd", "/static/"])
async def test_static_files_stay_in_their_folder(client, path):
    response = await client.get(URL(path, encoded=True))
    assert response.status in (403, 404)


@pytest.mark.parametrize("host, origin, status", [
    ("khatt.example", "https://khatt.example", 200),
    ("khatt.example", "http://khatt.example", 403),
    ("khatt.example", "https://evil.example", 403),
    ("evil.example", "https://evil.example", 403),
    ("khatt.example.evil.example", "https://khatt.example", 403),
])
async def test_only_the_configured_site_is_accepted(aiohttp_client, data, host, origin, status):
    """Behind an HTTPS proxy the app answers to one public name, and only to that site's own page."""
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data, "khatt.example"))
    response = await client.get("/api/handwritings", headers={"Host": host, "Origin": origin})
    assert response.status == status
