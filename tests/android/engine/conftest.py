"""A program that is older than its sources would pass or fail for the wrong reason."""
import importlib.util
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[3] / "android" / "engine" / "build.py"


@pytest.fixture(scope="session", autouse=True)
def built_from_these_sources():
    spec = importlib.util.spec_from_file_location("engine_build", BUILD)
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    if not (build.BUILT / "khatt-engine").exists():
        return  # the tests that need it are skipped
    known = build.SOURCES.read_text() if build.SOURCES.exists() else None
    if known != build.fingerprint():
        pytest.fail("android/engine/build/khatt-engine is older than its sources: uv run python android/engine/build.py host", pytrace=False)
