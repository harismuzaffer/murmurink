"""Build the program that learns a handwriting in the browser, and pack its data: `uv run python browser/learning/build.py`.

Needs the reader that `murmurink.handwriting.download` has installed, and the Rust toolchain that browser/README.md
describes. No network. Everything goes to models/browser-learning/, or a folder given as argument, in the form that web/engine/files.js reads:
    learning, learning-relaxed, ...-threads   the program: as built, with "relaxed SIMD", and both for several threads
    learning-reader    the network that reads Arabic, with 16-bit weights: networks.py
    learning-letters   the characters that it knows, in the order of their numbers
    learning-reader-ur, learning-letters-ur   the same for Urdu with 8-bit weights, if that reader is installed
    learning-reader-en, learning-letters-en   the same for English with 16 bits; the second line of its letters is a word list
    learning-font      size and centre line of every letter of the base font

The reader has no stated licence. Until that is settled, this folder must stay on the computer that built it.
"""
import json
import shutil
import sys
import tempfile
from os.path import commonprefix
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "browser"), str(HERE)]

import numpy as np  # noqa: E402  (these need the line above)

import build as speech_build  # noqa: E402
import networks  # noqa: E402
from build_page_data import letter_forms  # noqa: E402
from murmurink.handwriting.base_font import BaseFont, thin  # noqa: E402
from murmurink.handwriting.letters import Letter  # noqa: E402

READER = ROOT / "models" / "handwriting" / "htr-small"
URDU_READER = ROOT / "models" / "handwriting" / "urdu-reader"
ENGLISH_READER = ROOT / "models" / "handwriting" / "english-reader"
TARGET = ROOT / "models" / "browser-learning"
WORDS = Path("murmurink/handwriting")


# ---------- the program ----------
def programs(place: Path) -> dict[str, bytes]:
    """The four versions of the program."""
    built = {}
    with tempfile.TemporaryDirectory(dir=place) as work:
        # A folder like the project's, because the program takes the common words from murmurink/handwriting/ and its english/.
        folder = Path(work) / "browser" / "learning"
        shutil.copytree(HERE, folder, ignore=shutil.ignore_patterns("target", "__pycache__"))
        for file in (ROOT / WORDS).rglob("common_words*.txt"):
            words = Path(work) / file.relative_to(ROOT)
            words.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file, words)
        more_memory = speech_build.THREADS.replace("--max-memory=536870912", "--max-memory=1073741824")
        for name, features in (("learning", speech_build.SIMD), ("learning-relaxed", f"{speech_build.SIMD},+relaxed-simd")):
            built[name] = speech_build.compile_rust(folder, "khatt_learning.wasm", features)
            built[f"{name}-threads"] = speech_build.compile_rust(
                folder, "khatt_learning.wasm", f"{features} {more_memory}",
                [speech_build.NIGHTLY], ["-Zbuild-std=std,panic_abort"])
    return built


# ---------- the readers ----------
def readers() -> dict[str, bytes]:
    """The network and the characters of each reader that is installed.

    Urdu has 8-bit weights: half the size, and hands learned from nine writers were as readable as with 16 bits. Arabic
    keeps its 16 bits, with which its hands were compared; English lost too much with 8 (docs/tickets/O2.md)."""
    made = {}
    for ending, folder, model, network, in_bytes in (("", READER, "model.safetensors", networks.arabic, False),
                                                     ("-ur", URDU_READER, "reader.onnx", networks.urdu, True),
                                                     ("-en", ENGLISH_READER, "reader.onnx", networks.english, False)):
        if (folder / model).exists():
            made |= {f"learning-reader{ending}": network(folder, in_bytes), f"learning-letters{ending}": networks.letters_of(folder)}
    if "learning-letters-en" in made:
        made["learning-letters-en"] += b"\n" + packed_words((ROOT / WORDS / "english" / "words.txt").read_text("ascii").split())
    return made


def packed_words(words: list[str]) -> bytes:
    """A sorted list with a digit for the letters that a word shares with the start of the one before: "going", "gone" is
    0going2ne. That is 225 kB instead of 593, and 93 to download. src/english/words.rs unpacks it."""
    parts, before = [], ""
    for word in words:
        shared = len(commonprefix([before, word])[:9])
        parts.append(f"{shared}{word[shared:]}")
        before = word
    return "".join(parts).encode("ascii")


# ---------- the base font ----------
def font_table() -> bytes:
    """Every letter that src/font.rs can be asked for, as 16-bit numbers."""
    font = BaseFont()
    signs = [Letter(chr(code), False, False) for code in sorted(font.font.face.unicodes) if code <= 0xFFFF]
    numbers = []
    for letter in dict.fromkeys(letter_forms() + signs):
        mask, baseline = font.mask(letter)
        bones = np.argwhere(thin(mask))
        codes = [*map(ord, letter.text), 0][:2]
        numbers += [*codes, letter.joined_right, letter.joined_left, mask.shape[1], baseline,
                    *(font.body(letter) or (0, 0, 0)), len(bones), *bones.ravel().tolist()]
    # Codes above 32767 are read as unsigned again.
    return np.array(numbers, np.int64).astype("<i2").tobytes()


def data() -> dict[str, bytes]:
    """The files besides the program."""
    return readers() | {"learning-font": font_table()}


def main(target: Path = TARGET) -> None:
    """Build everything into a new folder, then put it in the place of the old one."""
    if not (READER / "model.safetensors").exists():
        sys.exit("The handwriting reader is not installed. Run: uv run python -m murmurink.handwriting.download")
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        folder = Path(work) / "new"
        folder.mkdir()
        manifest = {}
        for name, content in (programs(Path(work)) | data()).items():
            cuts = range(0, len(content), speech_build.PART)
            manifest[name] = [speech_build.write_part(folder, f"{name}.{number}", content[start:start + speech_build.PART])
                              for number, start in enumerate(cuts)]
        (folder / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
        shutil.rmtree(target, ignore_errors=True)
        folder.rename(target)
    size = sum(part["packed"] for parts in manifest.values() for part in parts)
    print(f"Wrote {target}: {size / 1e6:.1f} MB to download")


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:2]))
