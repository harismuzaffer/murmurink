"""The networks that read handwriting, run by our own program from the files of browser/learning/networks.py, against
onnxruntime. The program for the browser has the same source."""
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

PROJECT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT / "browser" / "learning"))
import networks  # noqa: E402  (found by the line above)

PROGRAM = PROJECT / "android" / "engine" / "build" / "khatt-network"
MODELS = PROJECT / "models" / "handwriting"
SEEN = 1e-4  # probabilities below this do not matter to any choice, and 16-bit weights move them the most
READERS = {  # folder, height of a line, what is paper and what is ink, columns per step
    "ar": ("htr-small", networks.arabic, 96, (0, 1), 4),
    "ur": ("urdu-reader", networks.urdu, 80, (1, -1), 4),
    "en": ("english-reader", networks.english, 48, (1, -1), 8),
}
pytestmark = pytest.mark.skipif(not PROGRAM.exists(), reason="not built: uv run python android/engine/build.py host")


def drawn_line(language: str, height: int, columns: int) -> np.ndarray:
    """Some words in the base font, from 0 (paper) to 1 (ink)."""
    import cv2

    from murmurink.handwriting.samples import Hand
    from tests.handwriting.make_page import make_page
    if language == "en":
        line = np.zeros((height, columns), np.uint8)
        cv2.putText(line, "Dear grandmother, thank you", (8, height * 3 // 4), cv2.FONT_HERSHEY_SCRIPT_SIMPLEX, 1.1, 255, 2, cv2.LINE_AA)
        return line.astype(np.float32) / 255
    hand = Hand(4.0, 90.0, 60.0, (0.45, 0.45), {"letter": [], "word": []}, {}, language=language)
    text = {"ar": "ذهب نوح مع صديق كريم إلى السوق", "ur": "آج میرے گھر میں بچے کھیل رہے ہیں"}[language]
    page = make_page(text, hand=hand).astype(np.float32)
    return cv2.resize(np.clip((245 - page) / 190, 0, 1), (columns, height), interpolation=cv2.INTER_AREA)


def by_onnxruntime(language: str, folder: Path, line: np.ndarray, writing: int) -> np.ndarray:
    """Log-probabilities of each step."""
    import onnxruntime
    session = onnxruntime.InferenceSession(str(folder / "reader.onnx"), providers=["CPUExecutionProvider"])
    picture = line[None, None]
    if language == "ar":
        return session.run(None, {"pictures": picture, "widths": np.array([writing])})[0][0]
    if language == "en":  # it was made for colours, and gives probabilities
        return np.log(np.maximum(session.run(None, {"x": np.repeat(picture, 3, 1)})[0][0], 1e-12))
    likeness = session.run(["logits"], {"image": picture})[0][0].astype(np.float64)
    return likeness - np.logaddexp.reduce(likeness, 1, keepdims=True)


@pytest.mark.parametrize(("language", "columns", "writing"), [
    ("ar", 1024, 1024), ("ar", 1024, 901), ("ar", 384, 384), ("ur", 1200, 1200), ("ur", 16, 16), ("en", 640, 640), ("en", 48, 48)])
def test_the_same_scores_as_onnxruntime(tmp_path, language, columns, writing):
    folder, network, height, (paper, ink), step = READERS[language]
    folder = MODELS / folder
    if not (folder / "reader.onnx").exists():
        pytest.skip("this reader is not installed")
    line = drawn_line(language, height, columns)
    line[:, writing:] = 0
    line = (paper + (ink - paper) * line).astype(np.float32)
    file = tmp_path / "network"
    file.write_bytes(network(folder))
    result = subprocess.run([PROGRAM, file, str(height), str(writing)], input=line.tobytes(), capture_output=True)
    assert result.returncode == 0, result.stderr
    wanted = by_onnxruntime(language, folder, line, writing)
    got = np.frombuffer(result.stdout, np.float32).reshape(-1, wanted.shape[1])
    steps = -(-writing // step)
    assert len(got) >= steps
    got, wanted = np.exp(got[:steps].astype(np.float64)), np.exp(wanted[:steps])
    if language == "en":  # only the letters of English were kept of many more
        wanted /= wanted.sum(1, keepdims=True)
    clear = np.sort(wanted, 1)[:, -1] - np.sort(wanted, 1)[:, -2] > 0.1
    assert (got.argmax(1) == wanted.argmax(1))[clear].all()
    assert np.abs(got - wanted).max(initial=0) < 0.03
    seen = wanted > SEEN
    assert np.abs(np.log(got[seen]) - np.log(wanted[seen])).max() < 0.3


@pytest.mark.parametrize("damage", [lambda file: file[:-2], lambda file: file + b"\0\0", lambda file: file[2:],
                                    lambda file: file.replace(b"look", b"jump", 1), lambda file: file.replace(b"convolve 0", b"convolve 9", 1)])
def test_a_damaged_file_is_refused(tmp_path, damage):
    folder = MODELS / "urdu-reader"
    if not (folder / "reader.onnx").exists():
        pytest.skip("this reader is not installed")
    file = tmp_path / "network"
    file.write_bytes(damage(networks.urdu(folder)))
    result = subprocess.run([PROGRAM, file, "80", "16"], input=np.ones((80, 16), np.float32).tobytes(), capture_output=True)
    assert result.returncode == 1 and b"damaged" in result.stderr
