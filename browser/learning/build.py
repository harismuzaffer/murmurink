"""Build the program that learns a handwriting in the browser, and pack its data: `uv run python browser/learning/build.py`.

Needs the reader that `khatt.handwriting.download` has installed, and the Rust toolchain that browser/README.md
describes. No network. Everything goes to models/browser-learning/, or a folder given as argument, in the form that web/engine/files.js reads:
    learning, learning-relaxed, ...-threads   the program: as built, with "relaxed SIMD", and both for several threads
    learning-reader    the weights of the reader as 16-bit floats, half the size
    learning-letters   the characters that the reader knows, in the order of their numbers
    learning-font      size and centre line of every letter of the base font

The reader has no stated licence. Until that is settled, this folder must stay on the computer that built it.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "browser")]

import numpy as np  # noqa: E402  (these need the line above)
from safetensors.numpy import load_file  # noqa: E402

import build as speech_build  # noqa: E402
from build_page_data import arabic_forms  # noqa: E402
from khatt.handwriting.base_font import BaseFont, thin  # noqa: E402
from khatt.handwriting.letters import Letter  # noqa: E402

READER = ROOT / "models" / "handwriting" / "htr-small"
TARGET = ROOT / "models" / "browser-learning"
LAYERS, STAGES = 6, 4
BLOCK = 8  # rows of a table that src/kernel.rs reads side by side


# ---------- the program ----------
def programs(place: Path) -> dict[str, bytes]:
    """The four versions of the program."""
    built = {}
    with tempfile.TemporaryDirectory(dir=place) as work:
        # A folder like the project's, because the program takes the common words from khatt/handwriting/.
        folder = Path(work) / "browser" / "learning"
        shutil.copytree(HERE, folder, ignore=shutil.ignore_patterns("target", "__pycache__"))
        words = Path("khatt/handwriting/common_words.txt")
        (Path(work) / words).parent.mkdir(parents=True)
        shutil.copy(ROOT / words, Path(work) / words)
        more_memory = speech_build.THREADS.replace("--max-memory=536870912", "--max-memory=1073741824")
        for name, features in (("learning", speech_build.SIMD), ("learning-relaxed", f"{speech_build.SIMD},+relaxed-simd")):
            built[name] = speech_build.compile_rust(folder, "khatt_learning.wasm", features)
            built[f"{name}-threads"] = speech_build.compile_rust(
                folder, "khatt_learning.wasm", f"{features} {more_memory}",
                [speech_build.NIGHTLY], ["-Zbuild-std=std,panic_abort"])
    return built


# ---------- the reader ----------
class ReaderWeights:
    """Puts the weights into the order in which src/network.rs takes them."""

    def __init__(self, weights: dict[str, np.ndarray]):
        self.weights = weights
        self.unused = {name for name in weights if not name.endswith("num_batches_tracked")}
        self.parts = []

    def take(self, name: str) -> np.ndarray:
        self.unused.discard(name)
        return self.weights[name].astype(np.float32)

    def table(self, weight: np.ndarray, bias: np.ndarray) -> None:
        """A table is stored in blocks of 8 rows, because the program computes 8 results at once."""
        rows, columns = weight.shape
        full = np.zeros((-(-rows // BLOCK) * BLOCK, columns), np.float32)
        full[:rows] = weight
        self.parts += [full.reshape(-1, BLOCK, columns).transpose(0, 2, 1).ravel(), bias]

    def linear(self, name: str, weight="weight", bias="bias") -> None:
        self.table(self.take(f"{name}.{weight}"), self.take(f"{name}.{bias}"))

    def scale(self, name: str) -> None:
        self.parts += [self.take(f"{name}.weight"), self.take(f"{name}.bias")]

    def convolution(self, name: str, norm: str) -> None:
        """A convolution with the batch norm after it, which is a fixed scale and shift once training is over."""
        scale = self.take(f"{norm}.weight") / np.sqrt(self.take(f"{norm}.running_var") + 1e-5)
        weight = self.take(f"{name}.weight") * scale[:, None, None, None]
        shift = self.take(f"{norm}.bias") - self.take(f"{norm}.running_mean") * scale
        self.table(weight.transpose(0, 2, 3, 1).reshape(len(weight), -1), shift)

    def packed(self) -> bytes:
        """All weights as 16-bit floats."""
        for stage in range(STAGES):
            self.convolution(f"cnn.{stage}.0", f"cnn.{stage}.1")
            self.convolution(f"cnn.{stage}.3", f"cnn.{stage}.4")
        self.linear("projection")
        self.scale("input_norm")
        for layer in (f"encoder.layers.{number}" for number in range(LAYERS)):
            self.scale(f"{layer}.norm1")
            self.linear(f"{layer}.self_attn", "in_proj_weight", "in_proj_bias")
            self.linear(f"{layer}.self_attn.out_proj")
            self.scale(f"{layer}.norm2")
            self.linear(f"{layer}.linear1")
            self.linear(f"{layer}.linear2")
        self.scale("encoder.norm")
        self.linear("classifier")
        if self.unused:
            sys.exit(f"The reader has parts that this program does not know: {sorted(self.unused)}")
        return np.concatenate([part.ravel() for part in self.parts]).astype("<f2").tobytes()


def reader_letters() -> bytes:
    """The characters of the reader, the one with number 1 first."""
    numbers = json.loads((READER / "vocab.json").read_text("utf-8"))
    letters = sorted(numbers, key=numbers.get)
    if [numbers[letter] for letter in letters] != list(range(1, len(letters) + 1)):
        sys.exit("The characters of the reader are not numbered from 1 on")
    return "".join(letters).encode()


# ---------- the base font ----------
def font_table() -> bytes:
    """Every letter that src/font.rs can be asked for, as 16-bit numbers."""
    font = BaseFont()
    signs = [Letter(chr(code), False, False) for code in sorted(font.font.face.unicodes) if code <= 0xFFFF]
    numbers = []
    for letter in dict.fromkeys(arabic_forms() + signs):
        mask, baseline = font.mask(letter)
        bones = np.argwhere(thin(mask))
        codes = [*map(ord, letter.text), 0][:2]
        numbers += [*codes, letter.joined_right, letter.joined_left, mask.shape[1], baseline,
                    *(font.body(letter) or (0, 0, 0)), len(bones), *bones.ravel().tolist()]
    # Codes above 32767 are read as unsigned again.
    return np.array(numbers, np.int64).astype("<i2").tobytes()


def data() -> dict[str, bytes]:
    """The files besides the program."""
    return {"learning-reader": ReaderWeights(load_file(READER / "model.safetensors")).packed(),
            "learning-letters": reader_letters(), "learning-font": font_table()}


def main(target: Path = TARGET) -> None:
    """Build everything into a new folder, then put it in the place of the old one."""
    if not (READER / "model.safetensors").exists():
        sys.exit("The handwriting reader is not installed. Run: uv run python -m khatt.handwriting.download")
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
