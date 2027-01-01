"""The real recogniser, for the tests that need it."""
import pytest

from murmurink.speech.setup import installed


@pytest.fixture(scope="session")
def engine():
    """The real engine, loaded once."""
    if not installed():
        pytest.skip("the recogniser is not installed: uv run python -m murmurink.speech.setup")
    from murmurink.speech.tinyasr import TinyEngine
    return TinyEngine()
