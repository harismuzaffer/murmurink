"""Live text from an offline model: re-decode the current phrase, commit it at each pause.

Silero VAD decides when someone is speaking. Nothing is decoded before speech
starts, which avoids invented words and idle CPU use.
"""
import numpy as np
import sherpa_onnx

RATE = 16000


class Rolling:
    def __init__(self, transcribe_timed, vad_model: str, interval=0.3, pause=0.5, max_phrase=12.0, keep=3.0):
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = vad_model
        config.silero_vad.min_silence_duration = pause
        config.silero_vad.min_speech_duration = 0.1
        config.sample_rate = RATE
        self.config = config
        self.transcribe = transcribe_timed  # audio -> (text, [(word, start second), ...])
        self.interval, self.max_phrase, self.keep = interval, max_phrase, keep

    def start(self):
        self.vad = sherpa_onnx.VoiceActivityDetector(self.config, buffer_size_in_seconds=60)
        self.pending = np.zeros(0, np.float32)  # samples not yet given to the VAD
        self.phrase = np.zeros(0, np.float32)
        self.committed, self.live = [], []
        self.speaking, self.decoded_at = False, 0

    def _voice(self, chunk) -> bool:
        self.pending = np.concatenate([self.pending, chunk])
        while len(self.pending) >= 512:
            self.vad.accept_waveform(self.pending[:512])
            self.pending = self.pending[512:]
        while not self.vad.empty():
            self.vad.pop()
        return self.vad.is_speech_detected()

    def _decode(self):
        self.decoded_at = len(self.phrase)
        words = self.transcribe(self.phrase)
        # Without a pause, freeze the older words so decoding time stays bounded.
        if len(self.phrase) > self.max_phrase * RATE and len(words) > 2:
            limit = len(self.phrase) / RATE - self.keep
            cut = next((i for i, (_, start) in enumerate(words) if start > limit), len(words) - 1)
            if cut > 0:
                self.committed += [w for w, _ in words[:cut]]
                offset = max(0, int((words[cut][1] - 0.08) * RATE))
                self.phrase = self.phrase[offset:]
                self.decoded_at = len(self.phrase)
                words = words[cut:]
        self.live = [w for w, _ in words]

    def _commit(self):
        self._decode()
        self.committed += self.live
        self.live, self.decoded_at = [], 0
        self.phrase = np.zeros(0, np.float32)

    def text(self) -> str:
        return " ".join(self.committed + self.live)

    def feed(self, chunk: np.ndarray) -> str:
        voiced = self._voice(chunk)
        self.phrase = np.concatenate([self.phrase, chunk])
        if voiced:
            self.speaking = True
            if len(self.phrase) - self.decoded_at >= self.interval * RATE:
                self._decode()
        elif self.speaking:
            self.speaking = False
            self._commit()
        else:
            self.phrase = self.phrase[-int(0.5 * RATE):]  # keep a short lead-in for word onsets
        return self.text()

    def finish(self) -> str:
        if self.speaking or self._voice(np.zeros(512, np.float32)):
            self._commit()
        return self.text()
