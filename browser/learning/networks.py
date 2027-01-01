"""The networks that read handwriting, in the form that src/network.rs runs.

A file begins with lines of text, then an empty line, then the weights in the order in which the steps need them:

    khatt-network 1 half        the form of the file, and whether its tables hold 16-bit floats ("half") or "bytes"
    convolve 0 32 3 3 ...       what the first step does, with which pictures and numbers
    norm 1 1e-05                the second step works with the result of the first

Picture 0 is the line, and each step makes the next one. `Network` below writes the steps, with the same names. A table of bytes
begins with the largest number of each row, as 16-bit floats; all other numbers are 16-bit floats in both forms.
"""
import json
from pathlib import Path

import numpy as np

BLOCK = 8  # rows of a table that src/kernel.rs reads side by side
MOST = 127  # the largest byte


class Network:
    """Collects steps and their weights. Each step returns the number of the picture that it makes."""

    def __init__(self, in_bytes: bool = False):
        self.lines = [f"khatt-network 1 {'bytes' if in_bytes else 'half'}"]
        self.parts = []
        self.in_bytes = in_bytes

    def step(self, name: str, *about) -> int:
        self.lines.append(" ".join(map(str, (name, *about))))
        return len(self.lines) - 1

    def convolve(self, picture: int, weight: np.ndarray, bias: np.ndarray, stride=(1, 1), pads=(0, 0, 0, 0), curve="-") -> int:
        """`weight` is channels out x channels in x rows x columns; `pads` are top, left, bottom, right."""
        to, _, *window = weight.shape
        self.table(weight.transpose(0, 2, 3, 1).reshape(to, -1), bias)
        return self.step("convolve", picture, to, *window, *stride, *pads, curve)

    def linear(self, picture: int, weight: np.ndarray, bias: np.ndarray, curve="-") -> int:
        """`weight` is numbers out x numbers in."""
        return self.convolve(picture, weight[:, :, None, None], bias, curve=curve)

    def filter(self, picture: int, weight: np.ndarray, bias: np.ndarray, stride=(1, 1), pads=(0, 0, 0, 0)) -> int:
        """A convolution of each channel by itself; `weight` is channels x 1 x rows x columns."""
        self.half(weight[:, 0].transpose(1, 2, 0), bias)
        return self.step("filter", picture, *weight.shape[2:], *stride, *pads)

    def norm(self, picture: int, weight: np.ndarray, bias: np.ndarray, least: float) -> int:
        self.half(weight, bias)
        return self.step("norm", picture, f"{least:.0e}")

    def half(self, *numbers: np.ndarray) -> None:
        for some in numbers:
            half = some.astype("<f2")
            if not np.isfinite(half).all():
                raise ValueError("A weight is too large for 16 bits")
            self.parts.append(half.tobytes())

    def table(self, weight: np.ndarray, bias: np.ndarray) -> None:
        """A table is stored in blocks of 8 rows, because the program computes 8 results at once."""
        rows, columns = weight.shape
        full = np.zeros((-(-rows // BLOCK) * BLOCK, columns), np.float32)
        full[:rows] = weight
        if self.in_bytes:
            most = np.abs(full).max(1).astype("<f2")
            self.parts.append(most.tobytes())
            step = np.maximum(most.astype(np.float32), 1e-7) / MOST
            full = np.clip(np.round(full / step[:, None]), -MOST, MOST).astype(np.int8)
        else:
            full = full.astype("<f2")
        self.parts.append(full.reshape(-1, BLOCK, columns).transpose(0, 2, 1).tobytes())
        self.half(bias)

    def file(self) -> bytes:
        text = "\n".join(self.lines) + "\n\n"
        return (text if len(text) % 2 == 0 else text[:-1] + "\n\n").encode() + b"".join(self.parts)


# ---------- Arabic ----------
def arabic(folder: Path, in_bytes: bool = False) -> bytes:
    """murmurink/handwriting/convert.py once more: convolutions, then a transformer that looks along the line."""
    from safetensors.numpy import load_file
    weights = load_file(folder / "model.safetensors")
    unused = {name for name in weights if not name.endswith("num_batches_tracked")}
    network = Network(in_bytes)

    def take(name: str) -> np.ndarray:
        unused.discard(name)
        return weights[name].astype(np.float32)

    def both(name: str) -> tuple[np.ndarray, np.ndarray]:
        return take(f"{name}.weight"), take(f"{name}.bias")

    def convolution(picture: int, name: str, norm: str, stride: tuple[int, int]) -> int:
        """With the batch norm after it, which is a fixed scale and shift once training is over."""
        scale = take(f"{norm}.weight") / np.sqrt(take(f"{norm}.running_var") + 1e-5)
        weight = take(f"{name}.weight") * scale[:, None, None, None]
        shift = take(f"{norm}.bias") - take(f"{norm}.running_mean") * scale
        return network.convolve(picture, weight, shift, stride, (1, 1, 1, 1), "gelu")

    x = 0
    for stage, stride in enumerate([(2, 2), (2, 2), (2, 1), (2, 1)]):
        x = convolution(x, f"cnn.{stage}.0", f"cnn.{stage}.1", stride)
        x = convolution(x, f"cnn.{stage}.3", f"cnn.{stage}.4", (1, 1))
    x = network.step("writing", network.step("rows", x), 4)
    x = network.norm(network.linear(x, *both("projection")), *both("input_norm"), 1e-5)
    x = network.step("places", x)
    for layer in (f"encoder.layers.{number}" for number in range(6)):
        mixed = network.linear(network.norm(x, *both(f"{layer}.norm1"), 1e-5),
                               take(f"{layer}.self_attn.in_proj_weight"), take(f"{layer}.self_attn.in_proj_bias"))
        seen = network.linear(network.step("look", mixed, 8), *both(f"{layer}.self_attn.out_proj"))
        x = network.step("add", x, seen)
        wide = network.linear(network.norm(x, *both(f"{layer}.norm2"), 1e-5), *both(f"{layer}.linear1"), "gelu")
        x = network.step("add", x, network.linear(wide, *both(f"{layer}.linear2")))
    network.linear(network.norm(x, *both("encoder.norm"), 1e-5), *both("classifier"))
    if unused:
        raise ValueError(f"The reader has parts that this program does not know: {sorted(unused)}")
    return network.file()


# ---------- networks that come as an ONNX file ----------
class OnnxWeights:
    """The weights of an ONNX file, one operation after the other, as the network uses them."""

    def __init__(self, file: Path):
        import onnx
        from onnx import helper, numpy_helper
        graph = onnx.load(str(file)).graph
        known = {tensor.name: numpy_helper.to_array(tensor) for tensor in graph.initializer}
        self.waiting = []
        for node in graph.node:
            about = {one.name: helper.get_attribute_value(one) for one in node.attribute}
            if node.op_type == "Constant":
                known[node.output[0]] = numpy_helper.to_array(about["value"])
            elif node.op_type in ("Cast", "Identity") and node.input[0] in known:
                known[node.output[0]] = known[node.input[0]].astype(np.float32)
            elif node.op_type in ("Conv", "MatMul", "BatchNormalization", "LayerNormalization", "Add", "Mul"):
                constants = [known[name].astype(np.float32) for name in node.input if name in known]
                if constants and constants[0].size > 1:
                    self.waiting.append((node.op_type, constants, about))

    def take(self, operation: str) -> tuple[list[np.ndarray], dict]:
        """The weights of the next operation, which must be this one."""
        name, constants, about = self.waiting.pop(0)
        if name != operation:
            raise ValueError(f"The network has another form: {name} instead of {operation}")
        return constants, about

    def next_is_filter(self) -> bool:
        return self.waiting[0][0] == "Conv" and self.waiting[0][2]["group"] > 1

    def linear(self) -> tuple[np.ndarray, np.ndarray]:
        (weight,), _ = self.take("MatMul")
        (bias,), _ = self.take("Add")
        return weight.T, bias.ravel()

    def convolution(self) -> tuple[np.ndarray, np.ndarray, tuple, tuple]:
        """Weight, bias, stride and pads, always for rows and columns."""
        (weight, *bias), about = self.take("Conv")
        if self.waiting[0][0] == "BatchNormalization" and not bias:
            (scale, shift, mean, spread), about_norm = self.take("BatchNormalization")
            scale = scale / np.sqrt(spread + about_norm["epsilon"])
            weight, bias = weight * scale[:, None, None, None], [shift - mean * scale]
        elif not bias:
            bias, _ = self.take("Add")
        rows, columns = weight.shape[2:] if weight.ndim == 4 else (1, weight.shape[2])
        stride, pads = about["strides"], about.get("pads", [0] * 2 * (weight.ndim - 2))
        if about.get("auto_pad") == b"SAME_UPPER":  # with steps of 1
            pads = [(rows - 1) // 2, (columns - 1) // 2, rows // 2, columns // 2]
        if weight.ndim == 3:  # along a sequence
            stride, pads = [1, *stride], [0, pads[0], 0, pads[1]]
        return weight.reshape(*weight.shape[:2], rows, columns), bias[0].ravel(), tuple(stride), tuple(pads)

    def end(self) -> None:
        if self.waiting:
            raise ValueError(f"The reader has parts that this program does not know: {len(self.waiting)}")


def urdu(folder: Path, in_bytes: bool = False) -> bytes:
    """Convolutions with a shorter way beside them, then a transformer that also has a filter along the line."""
    weights, network = OnnxWeights(folder / "reader.onnx"), Network(in_bytes)
    x = 0
    for _ in range(4):
        long = network.convolve(x, *weights.convolution(), "gelu")
        long = network.convolve(long, *weights.convolution(), "gelu")
        x = network.step("add", long, network.convolve(x, *weights.convolution()))
    x = network.convolve(x, *weights.convolution(), "gelu")
    near = network.convolve(curve(network, network.filter(x, *weights.convolution()), "gelu"), *weights.convolution())
    x = network.step("add", x, near)

    def norm(picture: int) -> int:
        (weight, bias), about = weights.take("LayerNormalization")
        return network.norm(picture, weight, bias, about["epsilon"])

    for _ in range(6):
        seen = network.step("look", network.linear(norm(x), *weights.linear()), 6)
        x = network.step("add", x, network.linear(seen, *weights.linear()))
        wide = network.linear(norm(x), *weights.linear(), "gelu")
        x = network.step("add", x, network.linear(wide, *weights.linear()))
        near = network.step("gate", network.linear(norm(x), *weights.linear()))
        near = curve(network, norm(network.filter(near, *weights.convolution())), "swish")
        x = network.step("add", x, network.linear(near, *weights.linear()))
    network.linear(norm(x), *weights.linear())
    weights.end()
    return network.file()


def curve(network: Network, picture: int, name: str) -> int:
    """A curve after a step that has none of its own."""
    return network.step("curve", picture, name)


def english(folder: Path, in_bytes: bool = False) -> bytes:
    """Many small convolutions, then two rounds of looking along the line."""
    weights, network = OnnxWeights(folder / "reader.onnx"), Network(in_bytes)
    (colours, bias, *about) = weights.convolution()
    # The network was made for coloured pictures. Ink has the same number three times, so the weights can be added.
    x = network.convolve(0, colours.sum(1, keepdims=True), bias, *about, "relu")
    fine = network.convolve(x, *weights.convolution(), "relu")
    fine = network.convolve(fine, *weights.convolution(), "relu")
    x = network.step("beside", network.step("highest", x, 2, 2, 1, 1, 0, 0, 1, 1), fine)
    x = network.convolve(x, *weights.convolution(), "relu")
    x = network.convolve(x, *weights.convolution(), "relu")
    while weights.next_is_filter():
        about = weights.convolution()
        x = network.filter(x, *about)
        if weights.waiting[0][1][0].shape[0] < weights.waiting[0][1][0].shape[1]:  # to fewer channels: how much each channel counts
            share = network.convolve(network.step("whole", x), *weights.convolution(), "relu")
            x = network.step("times", x, network.convolve(share, *weights.convolution(), "hard-sigmoid"))
        wide = network.convolve(x, *weights.convolution(), "gelu")
        wide = network.convolve(wide, *weights.convolution())
        x = wide if about[2] != (1, 1) else network.step("add", x, wide)
    x = network.step("average", x, 3, 2, 3, 2, 0, 0, 0, 0)
    beside = network.convolve(x, *weights.convolution(), "swish")
    x = network.convolve(x, *weights.convolution(), "swish")
    x = network.step("add", x, curve(network, network.filter(x, *weights.convolution()), "swish"))

    def norm(picture: int, least: float) -> int:
        (weight,), _ = weights.take("Mul")
        (bias,), _ = weights.take("Add")
        return network.norm(picture, weight.ravel(), bias.ravel(), least)

    for _ in range(2):
        seen = network.step("look", network.linear(norm(x, 1e-5), *weights.linear()), 8)
        x = network.step("add", x, network.linear(seen, *weights.linear()))
        wide = network.linear(norm(x, 1e-5), *weights.linear(), "swish")
        x = network.step("add", x, network.linear(wide, *weights.linear()))
    x = network.step("add", norm(x, 1e-6), beside)
    network.linear(x, *weights.linear())
    weights.end()
    return network.file()


# ---------- their letters ----------
def letters_of(folder: Path) -> bytes:
    """The characters that a reader knows, the one with number 1 first. 0 means "no letter"."""
    if (folder / "letters.json").exists():  # English
        letters = json.loads((folder / "letters.json").read_text("utf-8"))[1:]
    else:
        known = json.loads((folder / "vocab.json").read_text("utf-8"))
        letters = known["chars"] if "chars" in known else sorted(known, key=known.get)  # Urdu, Arabic
        if "chars" not in known and [known[letter] for letter in letters] != list(range(1, len(letters) + 1)):
            raise ValueError("The characters of the reader are not numbered from 1 on")
    if any(len(letter) != 1 for letter in letters):
        raise ValueError("The reader knows letters of more than one character")
    return "".join(letters).encode()
