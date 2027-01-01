"""The speech engine, handwriting method, harakat and finders of fixes in use. To swap one, change its line here.

Building `SpeechEngine` loads the model. It raises `SpeechError`, with what to do about it, if it cannot.
"""
from murmurink import harakat  # noqa: F401
from murmurink.fixes import phrases, slips  # noqa: F401
from murmurink.handwriting import imitation as handwriting  # noqa: F401
from murmurink.speech.tinyasr import SpeechError, TinyEngine as SpeechEngine  # noqa: F401
