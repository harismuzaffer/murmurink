"""Feed non-speech audio and print any text the recogniser invents.

Usage: noise.py ENGINE [ENGINE ...]
"""
import sys

import numpy as np

import data
import engines

RATE = data.RATE
rng = np.random.default_rng(3)


def at_db(signal: np.ndarray, db: float) -> np.ndarray:
    """Scale a signal to the given RMS level in dB below full scale."""
    return (signal / np.sqrt((signal ** 2).mean()) * 10 ** (db / 20)).astype(np.float32)


def pink(seconds: float) -> np.ndarray:
    count = int(seconds * RATE)
    spectrum = np.fft.rfft(rng.standard_normal(count))
    return np.fft.irfft(spectrum / np.sqrt(np.maximum(np.arange(len(spectrum)), 1)), count)


def clicks(seconds: float) -> np.ndarray:
    """Keyboard-like bursts, about five a second."""
    audio = np.zeros(int(seconds * RATE))
    for start in rng.integers(0, len(audio) - 400, int(seconds * 5)):
        audio[start:start + 400] += rng.standard_normal(400) * np.exp(-np.arange(400) / 60)
    return audio


def sounds() -> dict[str, np.ndarray]:
    time = np.arange(15 * RATE) / RATE
    chord = sum(np.sin(2 * np.pi * f * time) for f in (220, 277, 330)) * (1 + np.sin(2 * np.pi * 2 * time))
    mix = data.load("fleurs", 40)
    babble = sum(np.resize(audio, 15 * RATE) for _, audio, _ in mix[:12])
    return {"digital silence": np.zeros(15 * RATE, np.float32),
            "quiet room, pink -60 dB": at_db(pink(15), -60),
            "fan, pink -40 dB": at_db(pink(15), -40),
            "loud pink -25 dB": at_db(pink(15), -25),
            "white -35 dB": at_db(rng.standard_normal(15 * RATE), -35),
            "50 Hz hum -40 dB": at_db(np.sin(2 * np.pi * 50 * time), -40),
            "keyboard clicks -35 dB": at_db(clicks(15), -35),
            "music chord -30 dB": at_db(chord, -30),
            "12-voice babble -40 dB": at_db(babble, -40)}


def main():
    cases = sounds()
    for name in sys.argv[1:]:
        engine = engines.build(name)
        for label, audio in cases.items():
            engine.start()
            texts = {engine.feed(audio[i:i + 1600]).strip() for i in range(0, len(audio), 1600)}
            final = engine.finish().strip()
            partials = sorted(texts - {"", final}, key=len)
            print(f"{name:22} {label:26} final={final!r} partials={len(partials)} {partials[:3]}", flush=True)


if __name__ == "__main__":
    main()
