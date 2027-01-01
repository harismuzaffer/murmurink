"""A real Firefox with a fake microphone, and the real server in its own process.

Firefox's fake microphone plays a steady tone through the normal getUserMedia path. That is
enough for the stand-in speech engine, which only checks how loud the sound is.
"""
import array
import math
import os
import socket
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

import pytest

BROWSERS = Path(__file__).parent / ".browsers"
PROJECT = Path(__file__).resolve().parents[2]
ENVIRONMENT = os.environ | {"PYTHONPATH": f"{PROJECT}{os.pathsep}{Path(__file__).parent}"}
STAND_INS = "stand_in_app"  # scripted speech: fast, and the same every time
REAL_PARTS = "murmurink"  # what the user starts
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(BROWSERS)

from playwright.sync_api import sync_playwright  # noqa: E402  (reads the path above)

from browser_tools import SWITCHES  # noqa: E402

FAKE_MICROPHONE = {
    "media.navigator.streams.fake": True,  # a tone instead of a device
    "media.navigator.audio.fake_frequency": 440,
    "media.navigator.permission.disabled": True,  # no permission question
}
CHROMIUM = os.environ.get("KHATT_CHROMIUM")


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


def chromium_microphone(folder: Path) -> list[str]:
    """Options for the same tone as in Firefox: Chromium's own fake microphone only beeps now and then."""
    file = folder / "tone.wav"
    rate = 16000
    samples = array.array("h", (round(12000 * math.sin(2 * math.pi * 440 * i / rate)) for i in range(rate)))  # one second, repeated
    with wave.open(str(file), "wb") as sound:
        sound.setparams((1, 2, rate, 0, "NONE", None))
        sound.writeframes(samples.tobytes())
    return ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream", f"--use-file-for-fake-audio-capture={file}"]


@pytest.fixture(scope="session")
def playwright():
    """One for all tests: a second one at the same time is refused."""
    with sync_playwright() as playwright:
        yield playwright


@pytest.fixture(scope="session")
def firefox(playwright, tmp_path_factory):
    """The browser of most tests. With KHATT_CHROMIUM=<program> it is that one: the Android app shows the page with Chromium."""
    if CHROMIUM:
        options = chromium_microphone(tmp_path_factory.mktemp("tone"))
        browser = playwright.chromium.launch(executable_path=CHROMIUM, args=options)
    elif list(BROWSERS.glob("firefox-*")):
        browser = playwright.firefox.launch(firefox_user_prefs=FAKE_MICROPHONE)
    else:
        pytest.skip("Firefox for tests is missing; docs/DEPENDENCIES.md says how to install it")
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
    # Chromium also logs each request that fails, even where a test wants that.
    page.on("console", lambda line: page.errors.append(line.text)
            if line.type == "error" and not line.text.startswith("Failed to load resource") else None)
    page.add_init_script(f"({SWITCHES})()")
    page.goto(server.address)
    yield page
    context.close()
    assert page.errors == []
