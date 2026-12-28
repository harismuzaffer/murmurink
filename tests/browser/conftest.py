"""A real Firefox with a fake microphone, and the real server in its own process.

Firefox's fake microphone plays a steady tone through the normal getUserMedia path. That is
enough for the stand-in speech engine, which only checks how loud the sound is.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

BROWSERS = Path(__file__).parent / ".browsers"
PROJECT = Path(__file__).resolve().parents[2]
ENVIRONMENT = os.environ | {"PYTHONPATH": f"{PROJECT}{os.pathsep}{Path(__file__).parent}"}
STAND_INS = "stand_in_app"  # scripted speech: fast, and the same every time
REAL_PARTS = "khatt"  # what the user starts
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS)

from playwright.sync_api import sync_playwright  # noqa: E402  (reads the path above)

FAKE_MICROPHONE = {
    "media.navigator.streams.fake": True,  # a tone instead of a device
    "media.navigator.audio.fake_frequency": 440,
    "media.navigator.permission.disabled": True,  # no permission question
}


class Server:
    """The app in its own process, on a free port and a temporary data folder."""

    def __init__(self, data, module, environment, *options):
        self.options = options
        self.module = module
        self.environment = ENVIRONMENT | environment
        with socket.socket() as free:
            free.bind(("127.0.0.1", 0))
            self.port = free.getsockname()[1]
        self.address = f"http://127.0.0.1:{self.port}"
        self.data = data
        self.start()

    def start(self):
        self.process = subprocess.Popen(
            [sys.executable, "-m", self.module, "--port", str(self.port), "--data", str(self.data),
             *self.options], cwd=PROJECT, env=self.environment)
        for _ in range(100):
            try:
                urllib.request.urlopen(self.address, timeout=1).close()
                return
            except OSError:
                time.sleep(0.05)
        self.stop()
        raise RuntimeError("the server did not start")

    def stop(self):
        self.process.terminate()
        self.process.wait(10)


@pytest.fixture
def server(tmp_path, request):
    """The app with the stand-ins, unless the test is marked `real_parts`."""
    marker = request.node.get_closest_marker("environment")
    extra = marker.kwargs if marker else {}
    is_real = request.node.get_closest_marker("real_parts") and "KHATT_APP" not in extra
    server = Server(tmp_path / "data", REAL_PARTS if is_real else STAND_INS, extra)
    yield server
    server.stop()


@pytest.fixture(scope="session")
def firefox():
    if not list(BROWSERS.glob("firefox-*")):
        pytest.skip("Firefox for tests is missing; docs/DEPENDENCIES.md says how to install it")
    with sync_playwright() as playwright:
        browser = playwright.firefox.launch(firefox_user_prefs=FAKE_MICROPHONE)
        yield browser
        browser.close()


@pytest.fixture
def page(firefox, server):
    """The app's page at desktop size. The test fails if the page logged an unexpected error."""
    context = firefox.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
    page = context.new_page()
    page.set_default_timeout(8000)
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.on("console", lambda line: page.errors.append(line.text) if line.type == "error" else None)
    page.goto(server.address)
    yield page
    context.close()
    assert page.errors == []
