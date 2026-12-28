"""One live dictation over a WebSocket: audio in, words and their ink out.

Three tasks do the work side by side. `listen` only collects audio, so the browser is never held up.
`recognise` feeds the speech engine on its own thread. `publish` sends the newest words; when it
falls behind it skips straight to the latest text instead of working through a queue.
"""
import asyncio
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from aiohttp import WSMsgType, web

from khatt.speech import SAMPLE_RATE, SpeechEngine, Transcript
from khatt.server.inker import Inker
from khatt.server.problems import Problem

log = logging.getLogger(__name__)

# Text goes out without ink after this long. Drawing normally takes a few milliseconds, and waiting
# for it avoids showing every word in the standard font first.
INK_DEADLINE = 0.03
START_TIMEOUT = 10
SECOND = SAMPLE_RATE * 2  # bytes
SLOW_BACKLOG = 30 * SECOND  # waiting audio at which the page is asked to stop; nothing is dropped
MAX_BACKLOG = 300 * SECOND  # the page did not stop: protects the memory
ENGINE_PATIENCE = 20  # seconds for one answer of the speech engine, after which it counts as stuck,
PATIENCE_PER_SECOND = 4  # and this much more for each second of audio it was given
SIGN_OF_LIFE = 2  # seconds between messages while the last words are worked out
VARIANTS = 4  # different drawings of a repeated word


class Disconnected(Exception):
    """The browser went away."""


class Dictation:
    """One recording, from the start message to the final text."""

    def __init__(self, socket: web.WebSocketResponse, engine: SpeechEngine, inker: Inker):
        self.socket = socket
        self.engine = engine
        self.inker = inker
        self.handwriting: str | None = None
        self.audio = bytearray()
        self.audio_changed = asyncio.Event()
        self.stopped = False
        self.asked_to_stop = False
        self.final_sent = False  # the page may start a new dictation; only late ink can follow
        self.transcript = Transcript()
        self.final = False
        self.changed = asyncio.Event()
        self.inks: dict[tuple[str, int], dict | None] = {}  # None: could not be drawn
        self.drawing: dict[tuple[str, int], asyncio.Task] = {}
        self.sent: list[dict] = []
        self.speech_thread = ThreadPoolExecutor(1, thread_name_prefix="speech")

    async def run(self) -> None:
        """Serve the dictation until its final text is sent or the browser leaves."""
        try:
            await self.read_start()
            async with asyncio.TaskGroup() as tasks:
                helpers = [tasks.create_task(self.prepare_ink()), tasks.create_task(self.listen()),
                           tasks.create_task(self.show_life())]
                tasks.create_task(self.recognise())
                await self.publish()
                for task in helpers:
                    task.cancel()
        except* (Disconnected, ConnectionResetError):
            log.info("The browser left during a dictation")
        except* Problem as group:
            await self.report(group.exceptions[0])
        except* Exception:
            log.exception("A dictation failed")
            await self.report(Problem("speech_failed"))
        finally:
            for task in self.drawing.values():
                task.cancel()
            self.speech_thread.shutdown(wait=False, cancel_futures=True)

    async def report(self, problem: Problem) -> None:
        """Tell the page what went wrong."""
        if not self.socket.closed:
            await self.socket.send_json(problem.as_dict())

    # Browser to server

    async def read_start(self) -> None:
        """Wait for the start message."""
        try:
            message = await self.socket.receive(timeout=START_TIMEOUT)
        except TimeoutError as error:
            raise Problem("bad_request") from error
        start = self.parse(message)
        handwriting = start.get("handwriting")
        if start.get("type") != "start" or not (handwriting is None or isinstance(handwriting, str)):
            raise Problem("bad_request")
        self.handwriting = handwriting

    @staticmethod
    def parse(message) -> dict:
        if message.type in (WSMsgType.CLOSE, WSMsgType.CLOSING, WSMsgType.CLOSED, WSMsgType.ERROR):
            raise Disconnected
        if message.type != WSMsgType.TEXT:
            raise Problem("bad_request")
        try:
            content = json.loads(message.data)
        except ValueError as error:
            raise Problem("bad_request") from error
        if not isinstance(content, dict):
            raise Problem("bad_request")
        return content

    async def listen(self) -> None:
        """Collect audio until the stop message, then only notice whether the page is still there."""
        while True:
            message = await self.socket.receive()
            if self.stopped:
                if message.type not in (WSMsgType.BINARY, WSMsgType.TEXT):
                    raise Disconnected
            elif message.type != WSMsgType.BINARY:
                if self.parse(message).get("type") != "stop":
                    raise Problem("bad_request")
                self.stopped = True
            elif len(message.data) % 2:
                raise Problem("bad_request")  # half a sample
            else:
                self.audio += message.data
                await self.check_backlog()
            self.audio_changed.set()

    async def check_backlog(self) -> None:
        """When recognition is far behind, ask the page to stop. What was said until then is still used."""
        if len(self.audio) > MAX_BACKLOG:
            self.stopped = True
        if len(self.audio) > SLOW_BACKLOG and not self.asked_to_stop:
            self.asked_to_stop = True
            await self.socket.send_json(Problem("too_slow").as_dict() | {"type": "please_stop"})

    async def show_life(self) -> None:
        """After stop, tell the page regularly that its last words are still being worked out."""
        while not self.final_sent:
            await asyncio.sleep(SIGN_OF_LIFE)
            if self.stopped and not self.final_sent:
                await self.socket.send_json({"type": "working"})

    async def prepare_ink(self) -> None:
        """Read the handwriting before the first word needs it."""
        if self.handwriting is None:
            return
        try:
            await self.inker.open(self.handwriting)
        except Problem as problem:
            log.warning("No ink for this dictation: %s", problem)

    # Speech

    async def recognise(self) -> None:
        """Feed everything that has arrived since the last call, then finish."""
        session = await self.ask_engine(self.engine.open)
        while self.audio or not self.stopped:
            await self.audio_changed.wait()
            self.audio_changed.clear()
            if not self.audio:
                continue
            pcm = np.frombuffer(bytes(self.audio), dtype="<i2").astype(np.float32) / 32768
            self.audio.clear()
            transcript = await self.ask_engine(session.feed, pcm, seconds=len(pcm) / SAMPLE_RATE)
            if transcript:
                self.update(transcript)
        transcript = await self.ask_engine(session.finish)
        self.final = True
        self.update(Transcript(transcript.settled + transcript.newest, []))

    async def ask_engine(self, call, *given, seconds: float = 0):
        """Run one engine call on its thread. A stuck engine must not keep the user waiting forever."""
        answer = asyncio.get_running_loop().run_in_executor(self.speech_thread, call, *given)
        try:
            return await asyncio.wait_for(answer, ENGINE_PATIENCE + PATIENCE_PER_SECOND * seconds)
        except TimeoutError as error:
            log.error("The speech engine did not answer in time")
            raise Problem("speech_stuck") from error  # its thread is left behind; a new dictation gets its own

    def update(self, transcript: Transcript) -> None:
        """Take over a new transcript, and hold the engine to its promise about settled words."""
        shown = self.transcript.settled
        if transcript.settled[:len(shown)] != shown:
            log.warning("The speech engine changed settled words; keeping the ones already shown")
            transcript = Transcript(shown + transcript.settled[len(shown):], transcript.newest)
        self.transcript = transcript
        self.changed.set()

    # Server to browser

    async def publish(self) -> None:
        """Send the latest words whenever text or ink has changed."""
        while True:
            await self.changed.wait()
            self.changed.clear()
            final = self.final
            words = self.words()
            await self.draw(words)
            await self.send(words, final)
            if final and not self.drawing:
                return

    def words(self) -> list[dict]:
        """The transcript as a list. The seed counts repeats, so a repeated word is not a copy."""
        texts = self.transcript.settled + self.transcript.newest
        seen = Counter()
        words = []
        for index, text in enumerate(texts):
            words.append({"text": text, "seed": seen[text] % VARIANTS,
                          "settled": index < len(self.transcript.settled)})
            seen[text] += 1
        return words

    async def draw(self, words: list[dict]) -> None:
        """Start drawing missing words and wait a moment for them."""
        if self.handwriting is None:
            return
        wanted = {(word["text"], word["seed"]) for word in words}
        for key in list(self.drawing):
            if key not in wanted:
                self.drawing.pop(key).cancel()  # the speech engine changed its mind
        for key in wanted - self.inks.keys() - self.drawing.keys():
            self.drawing[key] = asyncio.create_task(self.draw_word(key))
        if self.drawing:
            await asyncio.wait(self.drawing.values(), timeout=INK_DEADLINE)

    async def draw_word(self, key: tuple[str, int]) -> None:
        """Draw one word. If that fails the word simply stays in the standard font."""
        try:
            self.inks[key] = await self.inker.reference(self.handwriting, *key)
        except Problem as problem:
            log.warning("No ink for a word: %s", problem)
            self.inks[key] = None
        except Exception:
            log.exception("Drawing a word failed")
            self.inks[key] = None
        del self.drawing[key]
        self.changed.set()

    async def send(self, words: list[dict], final: bool) -> None:
        """Send the words from the first one that differs from what the page has."""
        words = [{"id": index, "text": word["text"], "settled": word["settled"],
                  "ink": self.inks.get((word["text"], word["seed"]))} for index, word in enumerate(words)]
        same = 0
        while same < min(len(words), len(self.sent)) and words[same] == self.sent[same]:
            same += 1
        if same == len(words) == len(self.sent) and not final:
            return
        self.sent = words
        self.final_sent = final
        await self.socket.send_json({"type": "text", "settled_from": same, "words": words[same:], "final": final})
