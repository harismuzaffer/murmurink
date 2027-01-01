"""Shared fixtures: the real app with the stand-ins, on a temporary data folder."""
import pytest

from murmurink.handwriting import stand_in
from murmurink.server.app import create_app
from murmurink.speech.stand_in import ScriptedEngine


def pytest_collection_modifyitems(items):
    """Browser tests go last: once Playwright runs, no other test in the process can use asyncio."""
    items.sort(key=lambda item: "browser" in item.path.parts)


@pytest.fixture(autouse=True)
def fast_learning(monkeypatch):
    monkeypatch.setattr(stand_in, "LEARNING_SECONDS", 0.05)


@pytest.fixture
def data(tmp_path):
    return tmp_path / "data"


@pytest.fixture
async def client(aiohttp_client, data):
    """A browser on the app's own page: it sends the right Origin."""
    client = await aiohttp_client(create_app(ScriptedEngine(), stand_in, data))
    client.session.headers["Origin"] = f"http://{client.host}:{client.port}"
    return client
