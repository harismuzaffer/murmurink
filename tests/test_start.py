"""Starting the app from the command line."""
import socket
import sys

import pytest

from khatt import __main__, parts
from khatt.speech.tinyasr import TinyEngine


def test_missing_speech_model_says_how_to_install_it(monkeypatch, tmp_path):
    monkeypatch.setattr(parts, "SpeechEngine", lambda: TinyEngine(tmp_path))
    monkeypatch.setattr(sys, "argv", ["khatt", "--port", "0"])
    with pytest.raises(SystemExit) as stopped:
        __main__.main()
    assert "uv run python -m khatt.speech.setup" in str(stopped.value)


def test_second_start_says_that_khatt_is_running(monkeypatch):
    """And says so before the speech model is loaded."""
    monkeypatch.setattr(parts, "SpeechEngine", lambda: pytest.fail("loaded the model first"))
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        port = other.getsockname()[1]
        monkeypatch.setattr(sys, "argv", ["khatt", "--port", str(port)])
        with pytest.raises(SystemExit) as stopped:
            __main__.main()
    assert f"http://127.0.0.1:{port}" in str(stopped.value)
