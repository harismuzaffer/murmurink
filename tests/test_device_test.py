"""What the server adds for the page that tests speech recognition in the browser."""
import pytest

from murmurink.server import app

ISOLATION = {"Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp"}


@pytest.fixture
def engine_files(tmp_path, monkeypatch):
    folder = tmp_path / "engine"
    folder.mkdir()
    (folder / "engine.0.abc.gz").write_bytes(b"\x1f\x8bprogram")
    (tmp_path / "secret.txt").write_text("private")
    monkeypatch.setattr(app, "ENGINE_FILES", folder)
    monkeypatch.setattr(app, "LEARNING_FILES", folder)


@pytest.mark.parametrize("path", ["/static/browser-test.html", "/static/engine/speech-worker.js", "/static/engine/learning/test.html"])
async def test_the_test_page_may_run_the_engine(client, path):
    response = await client.get(path)
    assert response.status == 200
    assert "'wasm-unsafe-eval'" in response.headers["Content-Security-Policy"]
    assert ISOLATION.items() <= dict(response.headers).items()


@pytest.mark.parametrize("path", ["/", "/static/app.js"])
async def test_the_rest_of_the_app_stays_strict(client, path):
    response = await client.get(path)
    assert "wasm" not in response.headers["Content-Security-Policy"]
    assert not ISOLATION.keys() & dict(response.headers).keys()


FOLDERS = pytest.mark.parametrize("folder", ["engine-files", "learning-files"])


@FOLDERS
async def test_engine_files(client, engine_files, folder):
    response = await client.get(f"/{folder}/engine.0.abc.gz", auto_decompress=False)
    assert response.status == 200
    assert await response.read() == b"\x1f\x8bprogram"


@FOLDERS
@pytest.mark.parametrize("name", ["missing.gz", ".hidden", "..%2Fsecret.txt", "%2e%2e/secret.txt", ""])
async def test_no_other_files(client, engine_files, folder, name):
    assert (await client.get(f"/{folder}/{name}")).status == 404
