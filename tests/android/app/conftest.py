"""What the tests of the Android app share: the device, and starting one test there."""
import functools
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tests" / "engine"))
CODE = "xyz.murmurink.app"
APP = "xyz.murmurink.app.check"  # beside the user's own Murmurink, which these tests never touch
DEVICE = os.environ.get("KHATT_DEVICE", "")
BUILT_APP = ROOT / "android/app/build/outputs/apk/check/app-check.apk"
MICROPHONE = "android.permission.RECORD_AUDIO"
SDK = Path(os.environ.get("ANDROID_HOME", Path.home() / "Android" / "Sdk"))


def adb(*command, **options) -> str:
    """Run an adb command on the device; returns its output."""
    result = subprocess.run([SDK / "platform-tools" / "adb", "-s", DEVICE, *command], capture_output=True, timeout=300, **options)
    assert result.returncode == 0, result.stderr.decode()
    return result.stdout.decode()


def run(test: str, **arguments: str) -> None:
    """One test, for example "AppTest#copies", in a process of its own."""
    extra = [part for name, value in arguments.items() for part in ("-e", name, value)]
    output = adb("shell", "am", "instrument", "-w", "-e", "class", f"{CODE}.{test}", *extra, f"{APP}.test/androidx.test.runner.AndroidJUnitRunner")
    assert "OK (1 test)" in output, output


@pytest.fixture(scope="session", autouse=True)
def device():
    """A phone that is named, unlocked, and has the app for the tests."""
    if not DEVICE:
        pytest.skip("KHATT_DEVICE names no phone; `adb devices` lists them")
    assert APP in adb("shell", "pm", "list", "packages", APP), "Install the app for the tests first"
    assert "mWakefulness=Awake" in adb("shell", "dumpsys", "power"), "Switch the phone's screen on and unlock it"
    assert "isKeyguardShowing=true" not in adb("shell", "dumpsys", "activity", "activities"), "Unlock the phone"
    yield
    adb("shell", "am", "force-stop", APP)


@functools.cache
def may_manage() -> bool:
    """Some makers, such as OnePlus, let the cable neither delete an app's data nor give it a permission."""
    try:
        return "Success" in adb("shell", "pm", "clear", APP)
    except AssertionError as refusal:
        if "SecurityException" not in str(refusal):
            raise
        return False


def reinstall(*options: str) -> None:
    """The app for the tests, never the user's own, as if it had not been there before."""
    adb("uninstall", APP)
    adb("install", *options, str(BUILT_APP))


@pytest.fixture
def fresh():
    """The app as after its installation."""
    if not may_manage():
        reinstall()
        return
    assert "Success" in adb("shell", "pm", "clear", APP)


@pytest.fixture
def allowed(fresh):
    """The same, but the microphone is allowed already."""
    if may_manage():
        adb("shell", "pm", "grant", APP, MICROPHONE)
    else:
        reinstall("-g")  # with all permissions that the app asks for


def put_backup(folder: Path) -> None:
    """A made-up handwriting where the test finds it."""
    from made_hand import made_hand

    made_hand(7).save(folder)
    meta = {"format": "khatt-handwriting", "version": 1, "name": "made", "created": 0, "pages": 1}
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("meta.json", json.dumps(meta))
        archive.write(folder / "profile.json", "profile.json")
        archive.write(folder / "ink.npz", "ink.npz")
    put("made.murmurink", file.getvalue())


def put(name: str, content: bytes) -> None:
    """A file in the app's cache, where the tests in the app find it."""
    adb("shell", f"run-as {APP} sh -c 'mkdir -p cache && cat > cache/{name}'", input=content)


def told() -> str:
    """What the test in the app has written down with Screen.tell()."""
    return adb("shell", f"run-as {APP} cat cache/told.txt")
