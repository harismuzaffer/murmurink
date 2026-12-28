"""The speech engine and handwriting method in use. To swap one, change its line here.

Building `SpeechEngine` loads the model. It raises `SpeechError`, with what to do about it, if it cannot.
"""
from khatt.handwriting import imitation as handwriting  # noqa: F401
from khatt.speech.tinyasr import SpeechError, TinyEngine as SpeechEngine  # noqa: F401
