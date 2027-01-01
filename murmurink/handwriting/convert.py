"""Turn the downloaded weights of the handwriting reader into the ONNX file that the app reads.

Setup only: it needs torch, which the app does without. The network is written here again, so that no
downloaded code runs. `python -m murmurink.handwriting.download` calls it.
"""
import json
import math
import warnings
from pathlib import Path

import numpy as np
import onnxruntime
import torch
from safetensors.torch import load_file
from torch import nn
from torch.nn import functional

from murmurink.handwriting.reader import HEIGHT

WIDTH, LAYERS, HEADS = 512, 6, 8
MAX_DIFFERENCE = 0.001  # between the log-probabilities of torch and of the file; 0.0001 was measured


class Network(nn.Module):
    """Convolutions, then a transformer; one row of letter scores per four picture columns."""

    def __init__(self, classes: int):
        super().__init__()
        self.cnn = nn.Sequential(stage(1, 32, (2, 2)), stage(32, 64, (2, 2)),
                                 stage(64, 128, (2, 1)), stage(128, 256, (2, 1)))
        self.projection = nn.Linear(256, WIDTH)
        self.input_norm = nn.LayerNorm(WIDTH)
        layer = nn.TransformerEncoderLayer(WIDTH, HEADS, 4 * WIDTH, 0.0, "gelu", batch_first=True, norm_first=True)
        self.encoder = nn.TransformerEncoder(layer, LAYERS, nn.LayerNorm(WIDTH), enable_nested_tensor=False)
        self.classifier = nn.Linear(WIDTH, classes)

    def forward(self, pictures, widths):
        """`widths` are the columns that hold writing; the rest of each picture is padding."""
        sequence = self.cnn(pictures).mean(2).transpose(1, 2)
        sequence = self.input_norm(self.projection(sequence))
        steps = torch.arange(sequence.shape[1])
        frequencies = torch.exp(torch.arange(0, WIDTH, 2) * (-math.log(10000.0) / WIDTH))
        angles = steps[:, None] * frequencies[None]
        sequence = sequence + torch.stack((angles.sin(), angles.cos()), -1).flatten(1)
        padding = steps[None] >= ((widths + 3) // 4)[:, None]
        for layer in self.encoder.layers:
            sequence = sequence + attention(layer.self_attn, layer.norm1(sequence), padding)
            sequence = sequence + layer.linear2(functional.gelu(layer.linear1(layer.norm2(sequence))))
        return self.classifier(self.encoder.norm(sequence)).log_softmax(-1)


def stage(inputs: int, outputs: int, stride: tuple[int, int]) -> nn.Sequential:
    return nn.Sequential(
        nn.Conv2d(inputs, outputs, 3, stride, 1, bias=False), nn.BatchNorm2d(outputs), nn.GELU(),
        nn.Conv2d(outputs, outputs, 3, 1, 1, bias=False), nn.BatchNorm2d(outputs), nn.GELU())


def attention(module: nn.MultiheadAttention, sequence, padding):
    """What `module` does, in single steps: torch's own version cannot be exported for lines of any width."""
    batch, steps, _ = sequence.shape
    mixed = functional.linear(sequence, module.in_proj_weight, module.in_proj_bias)
    query, key, value = mixed.reshape(batch, steps, 3, HEADS, WIDTH // HEADS).permute(2, 0, 3, 1, 4)
    match = query @ key.transpose(-1, -2) / math.sqrt(WIDTH // HEADS)
    match = match.masked_fill(padding[:, None, None], -1e9).softmax(-1)
    return module.out_proj((match @ value).transpose(1, 2).reshape(batch, steps, WIDTH))


def convert(folder: Path, target: Path) -> None:
    """Write `target` from the weights in `folder`, and check that it reads like them."""
    letters = json.loads((folder / "vocab.json").read_text("utf-8"))
    network = Network(len(letters) + 1)
    network.load_state_dict(load_file(str(folder / "model.safetensors")))
    network.eval()
    example = torch.rand(1, 1, HEIGHT, 640), torch.tensor([640])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # the older exporter is meant: the new one needs one more package
        torch.onnx.export(network, example, str(target), dynamo=False, opset_version=17,
                          input_names=["pictures", "widths"], output_names=["scores"],
                          dynamic_axes={"pictures": {3: "columns"}, "scores": {1: "steps"}})
    check(network, target)


def check(network: Network, target: Path) -> None:
    """Compare the file with the network on lines of other widths than the exported example."""
    session = onnxruntime.InferenceSession(str(target), providers=["CPUExecutionProvider"])
    for width in (400, 1200, 2704):
        pictures, widths = torch.rand(1, 1, HEIGHT, width), torch.tensor([width - 10])
        with torch.inference_mode():
            wanted = network(pictures, widths).numpy()
        scores, = session.run(None, {"pictures": pictures.numpy(), "widths": widths.numpy()})
        difference = float(np.abs(scores - wanted).max())
        if difference > MAX_DIFFERENCE:
            raise RuntimeError(f"The converted reader differs from its weights by {difference:.4f}")
