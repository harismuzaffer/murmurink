"""The app with the scripted speech engine and the font handwriting, for the fast browser tests.

It takes the same options as `python -m murmurink`, which always runs the real parts. FINISH_SECONDS in the
environment makes the last words take that long, as on a very busy computer. KHATT_APP="real ink" keeps the scripted speech but draws
with the real handwriting method. INK_SECONDS makes drawing each word take that long.
"""
import os
import time

from murmurink import parts
from murmurink.__main__ import open_accounts, read_options, serve
from murmurink.handwriting import stand_in
from murmurink.speech.stand_in import ScriptedEngine, ScriptedSession


class SlowSession(ScriptedSession):
    """Recognises like the stand-in, but takes its time at the end."""

    def finish(self):
        time.sleep(float(os.environ.get("FINISH_SECONDS", 0)))
        return super().finish()


class SlowProfile(stand_in.FontProfile):
    """Draws like the stand-in, but slowly."""

    def draw_word(self, word, seed):
        time.sleep(float(os.environ["INK_SECONDS"]))
        return super().draw_word(word, seed)


class Engine(ScriptedEngine):
    """Opens slow sessions."""

    def open(self, *_):
        return SlowSession()


if __name__ == "__main__":
    if "INK_SECONDS" in os.environ:
        stand_in.FontProfile = SlowProfile
    method = parts.handwriting if os.environ.get("KHATT_APP") == "real ink" else stand_in
    options = read_options()
    serve(Engine(), method, options, open_accounts(options))
