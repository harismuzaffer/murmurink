"""Live streaming text, plus a second model that corrects each phrase once it is finished.

The live text never waits for the correction: it runs on a worker thread, and
its result replaces only the words of the finished phrase.
"""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import sherpa_onnx

RATE = 16000


class Corrected:
    def __init__(self, live, transcribe, vad_model: str, pause: float = 0.4, longest: float = 20.0):
        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = vad_model
        config.silero_vad.min_silence_duration = pause
        config.silero_vad.min_speech_duration = 0.1
        # The default would cut the speech state after 5 s; phrases end only at real pauses here.
        config.silero_vad.max_speech_duration = 1000.0
        config.sample_rate = RATE
        self.config, self.live, self.transcribe = config, live, transcribe
        self.longest = int(longest * RATE)
        self.worker = ThreadPoolExecutor(max_workers=1)

    def start(self):
        self.live.start()
        self.vad = sherpa_onnx.VoiceActivityDetector(self.config, buffer_size_in_seconds=60)
        self.unseen = np.zeros(0, np.float32)
        self.phrase = np.zeros(0, np.float32)
        self.phrases = []    # finished phrases: [live words, correction future or None]
        self.taken = 0       # live words already assigned to a finished phrase
        self.words = []
        self.speaking = False

    def _voiced(self, chunk: np.ndarray) -> bool:
        self.unseen = np.concatenate([self.unseen, chunk])
        while len(self.unseen) >= 512:
            self.vad.accept_waveform(self.unseen[:512])
            self.unseen = self.unseen[512:]
        while not self.vad.empty():
            self.vad.pop()
        return self.vad.is_speech_detected()

    def _close_phrase(self):
        # Very long unbroken phrases keep their live text, which bounds the final wait.
        job = None
        if self.words[self.taken:] and len(self.phrase) <= self.longest:
            job = self.worker.submit(self.transcribe, self.phrase)
        self.phrases.append([self.words[self.taken:], job])
        self.taken = len(self.words)
        self.phrase = np.zeros(0, np.float32)

    def _text(self, wait: bool = False) -> str:
        parts = []
        for live_words, job in self.phrases:
            corrected = job.result() if job and (wait or job.done()) else ""
            parts.append(corrected or " ".join(live_words))
        return " ".join(parts + self.words[self.taken:]).strip()

    def feed(self, chunk: np.ndarray) -> str:
        self.words = self.live.feed(chunk).split()
        self.phrase = np.concatenate([self.phrase, chunk])
        voiced = self._voiced(chunk)
        if self.speaking and not voiced:
            self._close_phrase()
        elif not self.speaking and not voiced:
            self.phrase = self.phrase[-RATE // 2:]  # keep a short lead-in for word onsets
        self.speaking = voiced
        return self._text()

    def finish(self) -> str:
        self.words = self.live.finish().split()
        if self.words[self.taken:]:
            self._close_phrase()
        return self._text(wait=True)
