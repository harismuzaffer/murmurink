"""Make the file that `reader.py` reads from the published PP-OCRv6 file. Setup only: it needs the package onnx.

The published reader ends in one score for each of 18,710 characters, most of them Chinese, and that table is 43% of
it. Leaving out rows changes nothing for the others: their shares keep their proportions. The weights become 16-bit
numbers. Together that makes 6 MB of 21 MB.
"""
import json
from pathlib import Path

import numpy as np
import onnx
import onnxruntime
from onnx import numpy_helper

from murmurink.handwriting.english.reader import HEIGHT, LETTERS, LETTERS_FILE, MODEL_FILE

SOURCE_MODEL, SOURCE_LETTERS = "inference.onnx", "inference.yml"
MAX_DIFFERENCE = 0.02  # between the shares of both files; 0.007 was measured


def convert(folder: Path) -> None:
    """Write the reader and its letters beside the published files, and check that it reads like them."""
    known = published_letters(folder / SOURCE_LETTERS)
    # Row 0 is "no letter", and the space comes after the last character.
    rows = [0] + [known.index(letter) + 1 for letter in LETTERS] + [len(known) + 1]
    model = onnx.load(str(folder / SOURCE_MODEL))
    keep_rows(model, len(known) + 2, rows)
    store_in_16_bits(model)
    onnx.checker.check_model(model)
    partial = folder / f"{MODEL_FILE}.part"  # renamed when it is whole and checked
    onnx.save(model, str(partial))
    check(folder / SOURCE_MODEL, partial, rows)
    (folder / LETTERS_FILE).write_text(json.dumps(["", *LETTERS, " "]), "utf-8")
    partial.rename(folder / MODEL_FILE)


def published_letters(file: Path) -> list[str]:
    """The list `character_dict` of the description, one entry per line, read without a YAML library."""
    found = []
    for line in file.read_text("utf-8").split("character_dict:\n")[1].split("\n"):
        if not line.startswith("  - "):
            break
        letter = line[4:]
        if letter.startswith("'") and len(letter) > 2:
            letter = letter[1:-1].replace("''", "'")
        elif letter.startswith('"') and len(letter) > 2:
            letter = json.loads(letter)
        found.append(letter)
    return found


def keep_rows(model: onnx.ModelProto, count: int, rows: list[int]) -> None:
    """Take only these rows of every table that has one for each character."""
    for tensor in model.graph.initializer:
        if count in tensor.dims:
            values = numpy_helper.to_array(tensor)
            values = np.take(values, rows, axis=values.shape.index(count))
            tensor.CopyFrom(numpy_helper.from_array(values, tensor.name))
    for output in model.graph.output:
        for size in output.type.tensor_type.shape.dim:
            if size.dim_value == count:
                size.dim_value = len(rows)
    del model.graph.value_info[:]  # sizes in between, which are no longer right; the runtime finds them itself


def store_in_16_bits(model: onnx.ModelProto) -> None:
    """Store the large tables in half the space. A Cast brings each back to 32 bits before it is used."""
    casts = []
    for tensor in model.graph.initializer:
        values = numpy_helper.to_array(tensor)
        if values.dtype != np.float32 or values.size <= 100:
            continue
        tensor.CopyFrom(numpy_helper.from_array(values.astype(np.float16), tensor.name))
        wide = f"{tensor.name}_wide"
        for node in model.graph.node:
            node.input[:] = [wide if name == tensor.name else name for name in node.input]
        casts.append(onnx.helper.make_node("Cast", [tensor.name], [wide], to=onnx.TensorProto.FLOAT))
    nodes = casts + list(model.graph.node)
    del model.graph.node[:]
    model.graph.node.extend(nodes)


def check(source: Path, target: Path, rows: list[int]) -> None:
    """Compare both files on pictures of different widths."""
    old, new = (onnxruntime.InferenceSession(str(file), providers=["CPUExecutionProvider"]) for file in (source, target))
    rng = np.random.default_rng(0)
    for width in (320, 1200, 2704):
        # Strokes instead of noise, in which there are no letters to be sure of.
        picture = np.ones((1, 3, HEIGHT, width), np.float32)
        for x in rng.integers(4, width - 8, width // 12):
            picture[:, :, rng.integers(5, 20):rng.integers(28, 44), x:x + 3] = -1
        wanted, shares = (session.run(None, {"x": picture})[0][0] for session in (old, new))
        wanted = wanted[:, rows] / wanted[:, rows].sum(1, keepdims=True)  # without the letters that were left out
        difference = float(np.abs(shares - wanted).max())
        if difference > MAX_DIFFERENCE:
            raise RuntimeError(f"The converted reader differs from the published one by {difference:.4f}")
