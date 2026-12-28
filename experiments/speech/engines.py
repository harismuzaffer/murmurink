"""One small adapter per recogniser, all with the same start/feed/finish interface."""
import json
import time
from pathlib import Path

import numpy as np

MODELS = Path("/home/tux/code/me/khatt/models/speech")
RATE = 16000


class SherpaStreaming:
    """True streaming transducer through sherpa-onnx (Nemotron, multilingual zipformer)."""

    def __init__(self, folder: str, language: str | None, threads: int, tail: float):
        import sherpa_onnx

        root = MODELS / folder

        def pick(part: str) -> str:
            files = sorted(root.glob(f"{part}*.onnx"), key=lambda p: "int8" not in p.name)
            return str(files[0])

        self.recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(root / "tokens.txt"), encoder=pick("encoder"),
            decoder=pick("decoder"), joiner=pick("joiner"), num_threads=threads)
        self.language = language
        self.tail = np.zeros(int(tail * RATE), dtype=np.float32)

    def start(self):
        self.stream = self.recognizer.create_stream()
        if self.language:
            self.stream.set_option("language", self.language)

    def _decode(self) -> str:
        while self.recognizer.is_ready(self.stream):
            self.recognizer.decode_stream(self.stream)
        return self.recognizer.get_result(self.stream)

    def feed(self, chunk: np.ndarray) -> str:
        self.stream.accept_waveform(RATE, chunk)
        return self._decode()

    def finish(self) -> str:
        # Silence pushes the last word through the encoder's look-ahead.
        self.stream.accept_waveform(RATE, self.tail)
        self.stream.input_finished()
        return self._decode()


class Vosk:
    """Kaldi streaming recogniser."""

    def __init__(self, folder: str):
        import vosk

        vosk.SetLogLevel(-1)
        self.model = vosk.Model(str(MODELS / folder))
        self.make = lambda: vosk.KaldiRecognizer(self.model, RATE)

    def start(self):
        self.recognizer = self.make()
        self.done = ""

    def feed(self, chunk: np.ndarray) -> str:
        pcm = (np.clip(chunk, -1, 1) * 32767).astype(np.int16).tobytes()
        if self.recognizer.AcceptWaveform(pcm):
            self.done += " " + json.loads(self.recognizer.Result())["text"]
            return self.done
        return self.done + " " + json.loads(self.recognizer.PartialResult())["partial"]

    def finish(self) -> str:
        return self.done + " " + json.loads(self.recognizer.FinalResult())["text"]


class Redecode:
    """Turn an offline recogniser into a live one by re-decoding all audio so far."""

    def __init__(self, transcribe, interval: float):
        self.transcribe = transcribe
        self.interval = int(interval * RATE)

    def start(self):
        self.audio = np.zeros(0, dtype=np.float32)
        self.decoded_at = 0
        self.text = ""

    def feed(self, chunk: np.ndarray) -> str:
        self.audio = np.concatenate([self.audio, chunk])
        if len(self.audio) - self.decoded_at >= self.interval:
            self.decoded_at = len(self.audio)
            self.text = self.transcribe(self.audio)
        return self.text

    def finish(self) -> str:
        return self.transcribe(self.audio)


class TwoStage:
    """Streaming model for live text, offline model for the text shown at the end."""

    def __init__(self, live, final):
        self.live, self.final = live, final

    def start(self):
        self.live.start()
        self.audio = []

    def feed(self, chunk: np.ndarray) -> str:
        self.audio.append(chunk)
        return self.live.feed(chunk)

    def finish(self) -> str:
        return self.final(np.concatenate(self.audio))


def fastconformer(threads: int, timed: bool = False):
    """NVIDIA Arabic FastConformer (offline transducer, int8)."""
    import sherpa_onnx

    root = MODELS / "fastconformer-ar"
    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(root / "encoder.int8.onnx"), decoder=str(root / "decoder.int8.onnx"),
        joiner=str(root / "joiner.int8.onnx"), tokens=str(root / "tokens.txt"),
        num_threads=threads, model_type="nemo_transducer")

    def transcribe(audio: np.ndarray) -> str:
        stream = recognizer.create_stream()
        stream.accept_waveform(RATE, audio)
        recognizer.decode_stream(stream)
        return stream.result if timed else stream.result.text

    return transcribe


def fastconformer_words(threads: int):
    """Same model, returning (word, start second) pairs for the rolling engine."""
    transcribe = fastconformer(threads, timed=True)

    def words(audio: np.ndarray):
        result = transcribe(audio)
        pairs = []
        for token, second in zip(result.tokens, result.timestamps):
            if token.startswith((" ", "▁")) or not pairs:
                pairs.append([token.strip(" ▁"), second])
            else:
                pairs[-1][0] += token
        return [(w, s) for w, s in pairs if w]

    return words


def whisper(folder: str, threads: int, beam: int = 1):
    """faster-whisper, int8, Arabic forced."""
    from faster_whisper import WhisperModel

    model = WhisperModel(str(MODELS / folder), device="cpu", compute_type="int8", cpu_threads=threads)

    def transcribe(audio: np.ndarray) -> str:
        segments, _ = model.transcribe(audio, language="ar", beam_size=beam,
                                       condition_on_previous_text=False)
        return " ".join(segment.text.strip() for segment in segments)

    return transcribe


def _session(path: Path, threads: int):
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


def nawah(threads: int, timed: bool = False):
    """Nawah 60M TDT, greedy decoding as described on its model card."""
    import kaldi_native_fbank as knf

    root = MODELS / "nawah"
    config = json.loads((root / "config.json").read_text())
    words = config["id_to_token"]
    if isinstance(words, dict):
        words = {int(k): v for k, v in words.items()}
    encoder = _session(root / "encoder.int8.onnx", threads)
    decoder = _session(root / "decoder.onnx", 1)
    joiner = _session(root / "joiner.onnx", 1)
    options = knf.FbankOptions()
    options.frame_opts.dither = 0
    options.frame_opts.snip_edges = False
    options.mel_opts.num_bins = 128

    def features(audio: np.ndarray) -> np.ndarray:
        fbank = knf.OnlineFbank(options)
        fbank.accept_waveform(RATE, (audio * 32768).tolist())
        fbank.input_finished()
        frames = [fbank.get_frame(i) for i in range(fbank.num_frames_ready)]
        return np.stack(frames).T[None].astype(np.float32)

    def transcribe(audio: np.ndarray) -> str:
        if len(audio) < RATE // 5:
            return [] if timed else ""
        encoded = encoder.run(None, {encoder.get_inputs()[0].name: features(audio)})[0][0]
        state = np.zeros((2, 1, 320), np.float32), np.zeros((2, 1, 320), np.float32)
        names = [i.name for i in decoder.get_inputs()]

        def step(token, state):
            values = [np.array([[token]], np.int64), *state]
            pred, h, c = decoder.run(None, dict(zip(names, values)))
            return pred.reshape(1, -1), (h, c)

        pred, state = step(0, state)
        joint_names = [i.name for i in joiner.get_inputs()]
        frame, emitted, output, times = 0, 0, [], []
        while frame < len(encoded):
            logits = joiner.run(None, dict(zip(joint_names, [encoded[frame:frame + 1], pred])))[0][0]
            token, duration = int(logits[:1024].argmax()), int(logits[1024:].argmax())
            if token == 0:
                duration = max(duration, 1)
            else:
                output.append(token)
                times.append(frame * 0.08)
                pred, state = step(token, state)
                emitted += 1
            if duration or emitted >= 10:
                frame += max(duration, 1)
                emitted = 0
        if timed:
            pairs = []
            for token, second in zip(output, times):
                if words[token].startswith("▁") or not pairs:
                    pairs.append([words[token].strip("▁"), second])
                else:
                    pairs[-1][0] += words[token]
            return [(w, s) for w, s in pairs if w]
        return "".join(words[t] for t in output).replace("▁", " ").strip()

    return transcribe


def moonshine(threads: int):
    """Moonshine streaming-tiny Arabic, whole-utterance decoding (accuracy check only)."""
    from tokenizers import Tokenizer

    root = MODELS / "moonshine-streaming-tiny-ar"
    config = json.loads((root / "streaming_config.json").read_text())
    tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
    nets = {n: _session(root / f, threads) for n, f in {
        "front": "frontend.onnx", "enc": "encoder_int8.onnx", "adapt": "adapter.onnx",
        "cross": "cross_kv_int8.onnx", "dec": "decoder_kv_int8.onnx"}.items()}

    def call(net, values):
        inputs = nets[net].get_inputs()
        return nets[net].run(None, dict(zip([i.name for i in inputs], values)))

    def transcribe(audio: np.ndarray) -> str:
        audio = np.pad(audio, (0, -len(audio) % 640)).astype(np.float32)
        states = []
        for item in nets["front"].get_inputs()[1:]:
            kind = np.int64 if "int64" in item.type else np.float32
            states.append(np.zeros(item.shape, kind))
        feats = call("front", [audio[None], *states])[0]
        memory = call("adapt", [call("enc", [feats])[0], np.array(0, np.int64).reshape(
            [1] * len(nets["adapt"].get_inputs()[1].shape))])[0]
        k_cross, v_cross = call("cross", [memory])
        cache = [np.zeros((6, 1, 8, 0, 40), np.float32)] * 2
        token, output = config["bos_id"], []
        for _ in range(int(len(audio) / RATE * 13) + 2):
            logits, *cache = call("dec", [np.array([[token]], np.int64), *cache, k_cross, v_cross])
            token = int(logits[0, -1].argmax())
            if token == config["eos_id"]:
                break
            output.append(token)
        return tokenizer.decode(output)

    return transcribe


def build(name: str, threads: int = 4):
    """Create an engine by its short name."""
    if name.startswith("nemotron"):
        return SherpaStreaming(name, "ar", threads, tail=1.2)
    if name == "zipformer8":
        return SherpaStreaming("zipformer8-hf", None, threads, tail=1.0)
    if name.startswith("tinyasr"):  # tinyasr[:LANG[:BEAM]] live, tinyasr-file[...] second pass only
        import tinyasr_engine

        base, language, beam = (name.split(":") + ["ar", "0"][name.count(":"):])[:3]
        if base == "tinyasr-file":
            return Redecode(tinyasr_engine.second_pass(threads, language, int(beam)), 1e9)
        return tinyasr_engine.TinyLive(threads, language, int(beam))
    if name.startswith("moonlive"):
        from moonshine_live import MoonshineLive

        return MoonshineLive(MODELS / "moonshine-streaming-tiny-ar", threads, float(name.partition("@")[2] or 0.2))
    if name.startswith("rolling"):  # rolling-MODEL@INTERVAL, e.g. rolling-nawah@0.2
        from rolling import Rolling

        model, _, interval = name.partition("@")
        words = nawah(threads, timed=True) if "nawah" in model else fastconformer_words(threads)
        return Rolling(words, str(MODELS / "silero_vad.onnx"), float(interval or 0.3), max_phrase=6.0, keep=2.5)
    if name.startswith("corrected"):  # corrected-320 = Nemotron 320 ms live + FastConformer
        from corrected import Corrected

        live = SherpaStreaming("nemotron-" + name.split("-")[1], "ar", threads, tail=1.2)
        return Corrected(live, fastconformer(threads), str(MODELS / "silero_vad.onnx"))
    if name == "twostage":
        return TwoStage(SherpaStreaming("nemotron-560", "ar", threads, tail=1.2), fastconformer(threads))
    if name == "vosk":
        return Vosk("vosk-model-ar-mgb2-0.4")
    base, _, interval = name.partition("@")
    factories = {"fastconformer": lambda: fastconformer(threads),
                 "nawah": lambda: nawah(threads),
                 "moonshine": lambda: moonshine(threads),
                 "whisper-small": lambda: whisper("whisper-small", threads),
                 "whisper-turbo": lambda: whisper("whisper-turbo", threads)}
    return Redecode(factories[base](), float(interval or 1e9))
