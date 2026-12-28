"""Incremental Moonshine streaming: encode only new audio, keep agreed words fixed.

A word is frozen once two passes in a row agree on it (the "local agreement"
rule); the decoder then restarts after the frozen part, so cost stays bounded.
"""
import json

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

RATE = 16000
HOP = 320  # samples per 50 Hz encoder frame


class MoonshineLive:
    def __init__(self, root, threads: int, interval: float = 0.2, max_segment: float = 60.0):
        def load(name):
            options = ort.SessionOptions()
            options.intra_op_num_threads = threads
            return ort.InferenceSession(str(root / name), options, providers=["CPUExecutionProvider"])

        self.front, self.encoder = load("frontend.onnx"), load("encoder_int8.onnx")
        self.adapter, self.cross, self.decoder = load("adapter.onnx"), load("cross_kv_int8.onnx"), load("decoder_kv_int8.onnx")
        self.config = json.loads((root / "streaming_config.json").read_text())
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.interval = max(640, int(interval * RATE) // 640 * 640)
        self.max_frames = int(max_segment * 50)

    def start(self):
        self.done = ""
        self.pending = np.zeros(0, np.float32)
        self._new_segment()

    def _new_segment(self):
        self.state = [np.zeros(i.shape, np.int64 if "int64" in i.type else np.float32)
                      for i in self.front.get_inputs()[1:]]
        self.features = np.zeros((1, 0, 320), np.float32)
        self.stable = np.zeros((1, 0, 320), np.float32)  # encoder frames that can no longer change
        self.frozen, self.previous = [], []

    @staticmethod
    def _run(net, values):
        return net.run(None, dict(zip([i.name for i in net.get_inputs()], values)))

    def _encode(self, samples: np.ndarray) -> np.ndarray:
        """Add audio and return the encoder output for the whole segment so far."""
        new, *self.state = self._run(self.front, [samples[None], *self.state])
        self.features = np.concatenate([self.features, new], axis=1)
        first_new = self.stable.shape[1]
        window = max(0, first_new - self.config["total_left_context"])
        encoded = self.encoder.run(None, {self.encoder.get_inputs()[0].name: self.features[:, window:]})[0]
        encoded = encoded[:, first_new - window:]
        settled = max(0, encoded.shape[1] - self.config["total_lookahead"])
        full = np.concatenate([self.stable, encoded], axis=1)
        self.stable = full[:, :first_new + settled]
        return full

    def _generate(self, encoded: np.ndarray) -> list[int]:
        """Greedy decoding that continues after the frozen tokens."""
        shape = [1] * len(self.adapter.get_inputs()[1].shape)
        memory = self._run(self.adapter, [encoded, np.zeros(shape, np.int64)])[0]
        k_cross, v_cross = self._run(self.cross, [memory])
        cache = [np.zeros((6, 1, 8, 0, 40), np.float32)] * 2
        tokens, step = [], [self.config["bos_id"], *self.frozen]
        limit = int(encoded.shape[1] / 50 * 13) + 2 - len(self.frozen)
        for _ in range(max(limit, 0)):
            logits, *cache = self._run(self.decoder, [np.array([step], np.int64), *cache, k_cross, v_cross])
            token = int(logits[0, -1].argmax())
            if token == self.config["eos_id"]:
                break
            tokens.append(token)
            step = [token]
        return tokens

    def _update(self, samples: np.ndarray):
        tokens = self._generate(self._encode(samples))
        agreed = 0
        while agreed < min(len(tokens), len(self.previous)) and tokens[agreed] == self.previous[agreed]:
            agreed += 1
        agreed = max(0, agreed - 3)  # the newest tokens sit in unsettled audio
        self.frozen += tokens[:agreed]
        self.previous = tokens[agreed:]
        if self.features.shape[1] >= self.max_frames:
            self.done = self.text()
            self._new_segment()

    def text(self) -> str:
        return (self.done + " " + self.tokenizer.decode(self.frozen + self.previous)).strip()

    def feed(self, chunk: np.ndarray) -> str:
        self.pending = np.concatenate([self.pending, chunk])
        ready = len(self.pending) // 640 * 640
        if ready >= self.interval:
            samples, self.pending = self.pending[:ready], self.pending[ready:]
            self._update(samples)
        return self.text()

    def finish(self) -> str:
        padding = -len(self.pending) % 640
        if len(self.pending):
            self._update(np.pad(self.pending, (0, padding)))
        return self.text()
