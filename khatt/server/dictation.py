"""One live dictation over a WebSocket: audio in, words and their ink out.

Four tasks do the work side by side. `listen` only collects audio, so the browser is never held up.
`recognise` feeds the speech engine on its own thread. `publish` sends the newest words; when it
falls behind it skips straight to the latest text instead of working through a queue. `add_harakat`
follows at a distance, one phrase at a time.
"""
import asyncio
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from aiohttp import WSMsgType, web

from khatt.speech import SAMPLE_RATE, SpeechEngine, Transcript
from khatt.server.harakat import Harakat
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
ARABIC = "ar"
PHRASE_END = tuple(".؟?!،؛:…")
SENTENCE_END = tuple(".؟?!…")
LONG_PHRASE = 15  # words without any mark after which harakat no longer wait for one
LONG_SENTENCE = 60  # words read together at most (and one phrase more), so that harakat stay quick


class Disconnected(Exception):
    """The browser went away."""


class Dictation:
    """One recording, from the start message to the final text."""

    def __init__(self, socket: web.WebSocketResponse, engine: SpeechEngine, inker: Inker, harakat: Harakat):
        self.socket = socket
        self.engine = engine
        self.inker = inker
        self.harakat = harakat
        self.handwriting: str | None = None
        self.language = ARABIC
        self.wants_harakat = False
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
        self.sent_changed = asyncio.Event()
        self.speech_thread = ThreadPoolExecutor(1, thread_name_prefix="speech")

    async def run(self) -> None:
        """Serve the dictation until its final text is sent or the browser leaves."""
        try:
            await self.read_start()
            async with asyncio.TaskGroup() as tasks:
                helpers = [tasks.create_task(self.prepare_ink()), tasks.create_task(self.listen()),
                           tasks.create_task(self.show_life())]
                tasks.create_task(self.recognise())
                harakat = tasks.create_task(self.add_harakat())
                await self.publish()
                await harakat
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
        # An older page leaves these out.
        self.language, self.wants_harakat = start.get("language", ARABIC), start.get("harakat", False)
        if self.language != ARABIC:
            self.handwriting = None  # it has only some of the letters, and a mix of ink and font looks untidy
        # The page offers only the languages that /api/abilities names.
        if self.language not in self.engine.languages() or not isinstance(self.wants_harakat, bool):
            raise Problem("bad_request")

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
        other_language = [] if self.language == ARABIC else [self.language]  # Arabic needs no asking
        session = await self.ask_engine(self.engine.open, *other_language)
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
            log.debug("No ink for a word: %s", problem)  # usual in English and Urdu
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
        self.sent_changed.set()

    # Harakat

    async def add_harakat(self) -> None:
        """Send settled words again with harakat, a phrase at a time, until the last one is done.

        Each phrase is read together with its sentence so far, because that gives far better harakat. It may
        also change the marks of earlier words in this sentence; those are sent again. Older ones never change.
        """
        if not (self.wants_harakat and self.language == ARABIC and self.harakat.installed()):
            return
        marked: list[str] = []  # the settled words with harakat, as far as they were sent
        sentence = 0  # where the words begin that are read together
        while not (self.final_sent and len(marked) == len(self.sent)):
            await self.sent_changed.wait()
            self.sent_changed.clear()
            texts, done = [word["text"] for word in self.sent if word["settled"]], len(marked)
            stop = phrase_end(texts, done, self.final_sent)
            if stop == done:
                continue
            sentence = next((i for i in range(done, sentence, -1) if texts[i - 1].endswith(SENTENCE_END)), sentence)
            if done - sentence >= LONG_SENTENCE:
                sentence = done
            marked = await self.mark_and_send(texts[:stop], marked, sentence)

    async def mark_and_send(self, texts: list[str], marked: list[str], sentence: int) -> list[str]:
        """Add harakat to texts[sentence:] and send what differs from `marked`. Returns all words with harakat."""
        try:
            fresh = marked[:sentence] + await self.harakat.add(texts[sentence:])
        except Exception:
            log.exception("Harakat could not be added")
            return marked + texts[len(marked):]  # these words simply stay without
        start = next((i for i, (old, new) in enumerate(zip(marked, fresh)) if old != new), len(marked))
        answer = []
        for index in range(start, len(fresh)):
            # The same seed as without harakat, so that the word keeps its form. One at a time, because
            # words that were just spoken wait for the same drawing thread.
            seed = texts[:index].count(texts[index]) % VARIANTS
            answer.append({"id": index, "text": fresh[index], "ink": await self.ink_with_harakat(fresh[index], seed)})
        await self.socket.send_json({"type": "harakat", "from": start, "words": answer})
        return fresh

    async def ink_with_harakat(self, text: str, seed: int) -> dict | None:
        """The ink of one word, or None if it cannot be drawn."""
        if self.handwriting is None:
            return None
        try:
            return await self.inker.reference(self.handwriting, text, seed)
        except Problem as problem:
            log.warning("No ink for a word with harakat: %s", problem)
        except Exception:
            log.exception("Drawing a word with harakat failed")
        return None


def phrase_end(texts: list[str], start: int, is_final: bool) -> int:
    """Where the last complete phrase of the settled words ends; `start` if there is none after it."""
    if is_final or len(texts) - start >= LONG_PHRASE:
        return len(texts)
    return next((stop for stop in range(len(texts), start, -1) if texts[stop - 1].endswith(PHRASE_END)), start)
