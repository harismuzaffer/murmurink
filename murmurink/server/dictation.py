"""One live dictation over a WebSocket: audio in, words and their ink out.

Four tasks do the work side by side. `listen` only collects audio, so the browser is never held up.
`recognise` feeds the speech engine on its own thread. `publish` sends the newest words; when it
falls behind it skips straight to the latest text instead of working through a queue. `improve`
follows the settled words at a distance, with fixes and harakat.
"""
import asyncio
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from typing import NamedTuple

import numpy as np
from aiohttp import WSMsgType, web

from murmurink.fixes import Fix, Heard
from murmurink.speech import SAMPLE_RATE, SpeechEngine, Transcript
from murmurink.server.fixer import Fixer
from murmurink.server.harakat import Harakat
from murmurink.server.inker import Inker
from murmurink.server.own_words import OwnWords
from murmurink.server.problems import Problem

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
WORDS_AHEAD = 2  # a word gets its harakat when this many words follow it, since its ending depends on them
HARAKAT_REST = 10  # while words are arriving, harakat rest this many times as long as they took: speech goes first
BEHIND = SECOND // 2  # waiting audio at which harakat pause until the recogniser has caught up
LONG_SENTENCE = 60  # words read together at most (and the new ones), so that harakat stay quick
FIX_CONTEXT = 20  # earlier words that are searched again together with the new ones


class Disconnected(Exception):
    """The browser went away."""


class Written(NamedTuple):
    """One word as it stands on the page after the sure fixes."""

    id: int  # of the settled word, or of the first one that a fix replaced
    part: int | None  # which word of the fix's text; None for a word that was not fixed
    text: str
    seed: int
    language: str = ARABIC


class Dictation:
    """One recording, from the start message to the final text."""

    def __init__(self, socket: web.WebSocketResponse, engine: SpeechEngine, inker: Inker, harakat: Harakat,
                 fixer: Fixer, own_words: OwnWords):
        self.socket = socket
        self.engine = engine
        self.inker = inker
        self.harakat = harakat
        self.fixer = fixer
        self.own_words = own_words
        self.hands: dict[str, str] = {}  # language: the handwriting that its words are drawn in
        self.language = ARABIC
        self.wants_harakat = False
        self.wants_fixes = True
        self.wants_notice = False  # of other languages than that of the start message
        self.audio = bytearray()
        self.audio_changed = asyncio.Event()
        self.stopped = False
        self.asked_to_stop = False
        self.final_sent = False  # the page may start a new dictation; only late ink can follow
        self.transcript = Transcript()
        self.final = False
        self.changed = asyncio.Event()
        # By handwriting, text and seed.
        self.inks: dict[tuple[str, str, int], dict | None] = {}  # None: could not be drawn
        self.drawing: dict[tuple[str, str, int], asyncio.Task] = {}
        self.sent: list[dict] = []
        self.sent_language: str | None = None  # the one in use, as the page knows it
        self.sent_changed = asyncio.Event()
        self.fixes: list[Fix] = []  # sent ones, counted in the words of the whole recording
        self.marked: list[tuple[Written, str]] = []  # words that were sent with harakat, and those
        self.next_harakat = 0.0  # the time until which they rest
        self.sentence = 0  # where the words begin that are read together for harakat
        self.speech_thread = ThreadPoolExecutor(1, thread_name_prefix="speech")

    async def run(self) -> None:
        """Serve the dictation until its final text is sent or the browser leaves."""
        try:
            await self.read_start()
            async with asyncio.TaskGroup() as tasks:
                helpers = [tasks.create_task(self.prepare_ink()), tasks.create_task(self.listen()),
                           tasks.create_task(self.show_life())]
                tasks.create_task(self.recognise())
                improving = tasks.create_task(self.improve())
                await self.publish()
                await improving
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
        if start.get("type") != "start":
            raise Problem("bad_request")
        self.hands = self.read_hands(start)
        # An older page leaves these out.
        self.language, self.wants_harakat = start.get("language", ARABIC), start.get("harakat", False)
        self.wants_fixes = start.get("fixes", True)
        self.wants_notice = start.get("notice", False)
        if not self.wants_notice:  # no word will need the others
            self.hands = {language: hand for language, hand in self.hands.items() if language == self.language}
        # The page offers only the languages that /api/abilities names.
        if self.language not in self.engine.languages():
            raise Problem("bad_request")
        if not all(isinstance(wish, bool) for wish in (self.wants_harakat, self.wants_fixes, self.wants_notice)):
            raise Problem("bad_request")

    @staticmethod
    def read_hands(start: dict) -> dict[str, str]:
        """The handwriting for each language. An older page names only the one for Arabic."""
        handwriting = start.get("handwriting")
        hands = start.get("handwritings", {} if handwriting is None else {ARABIC: handwriting})
        if not isinstance(hands, dict) or not all(isinstance(hand, str) for hand in hands.values()):
            raise Problem("bad_request")
        return hands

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
        """Read the handwritings before the first word needs them, that of the spoken language first."""
        for language in sorted(self.hands, key=lambda one: one != self.language):
            try:
                await self.inker.open(self.hands[language])
            except Problem as problem:
                log.warning("No ink for the words in %s: %s", language, problem)

    # Speech

    async def recognise(self) -> None:
        """Feed everything that has arrived since the last call, then finish."""
        languages = self.engine.languages() if self.wants_notice else [self.language]
        expected = dict.fromkeys(languages, [])
        if self.wants_fixes:
            for language in languages:
                expected[language] = await self.ask_engine(self.fixer.expected, language, self.own_words.words)
        first = expected.pop(self.language)
        session = await self.ask_engine(self.engine.open, self.language, first, expected)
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
        self.update(replace(transcript, settled=transcript.settled + transcript.newest, newest=[]))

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
            transcript = replace(transcript, settled=shown + transcript.settled[len(shown):])
        self.transcript = transcript
        self.changed.set()

    def language_of(self, index: int) -> str:
        """The language of a word. That of a settled word never changes."""
        languages = self.transcript.languages
        return languages[index] if index < len(languages) else self.language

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
            words.append({"text": text, "seed": seen[text] % VARIANTS, "language": self.language_of(index),
                          "settled": index < len(self.transcript.settled)})
            seen[text] += 1
        return words

    async def draw(self, words: list[dict]) -> None:
        """Start drawing missing words and wait a moment for them.

        A handwriting has only some of the letters of other languages than its own, and a mix of ink and font looks
        untidy. So their words get no ink at all.
        """
        if not self.hands:
            return
        wanted = {self.key(word) for word in words if word["language"] in self.hands}
        for key in list(self.drawing):
            if key not in wanted:
                self.drawing.pop(key).cancel()  # the speech engine changed its mind
        for key in wanted - self.inks.keys() - self.drawing.keys():
            self.drawing[key] = asyncio.create_task(self.draw_word(key))
        if self.drawing:
            await asyncio.wait(self.drawing.values(), timeout=INK_DEADLINE)

    def key(self, word: dict) -> tuple[str | None, str, int]:
        """Where the ink of a word is kept."""
        return self.hands.get(word["language"]), word["text"], word["seed"]

    async def draw_word(self, key: tuple[str, str, int]) -> None:
        """Draw one word. If that fails the word simply stays in the standard font."""
        try:
            self.inks[key] = await self.inker.reference(*key)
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
        words = [self.for_page(index, word) for index, word in enumerate(words)]
        language = self.transcript.language
        same = 0
        while same < min(len(words), len(self.sent)) and words[same] == self.sent[same]:
            same += 1
        if same == len(words) == len(self.sent) and language == self.sent_language and not final:
            return
        self.sent, self.sent_language = words, language
        self.final_sent = final
        message = {"type": "text", "settled_from": same, "words": words[same:], "final": final}
        await self.socket.send_json(message | ({"language": language} if language else {}))
        self.sent_changed.set()

    def for_page(self, index: int, word: dict) -> dict:
        """One word as the page gets it. Its language is only told if other languages are noticed."""
        ink = self.inks.get(self.key(word))
        told = {"language": word["language"]} if self.transcript.languages else {}
        return {"id": index, "text": word["text"], "settled": word["settled"], "ink": ink} | told

    # Fixes and harakat

    async def improve(self) -> None:
        """Follow the settled words: look for fixes, then add harakat to the words as they stand after those."""
        with_harakat = self.wants_harakat and self.harakat.installed()
        searched, is_last = 0, False
        while not is_last:
            await self.sent_changed.wait()
            self.sent_changed.clear()
            is_last = self.final_sent
            words = [word["text"] for word in self.sent if word["settled"]]
            newest = [word["text"] for word in self.sent[len(words):] if word.get("language", self.language) == ARABIC]
            while self.wants_fixes and searched < len(words):
                first, stop = self.same_language(searched, len(words))
                await self.send_fixes(words, max(first, searched - FIX_CONTEXT), stop)
                searched = stop
            if with_harakat:
                # Words of other languages have none, and say nothing about the ending of an Arabic word.
                arabic = [word for word in self.written(words) if word.language == ARABIC]
                if arabic:
                    await self.add_harakat(arabic, newest)

    def same_language(self, index: int, count: int) -> tuple[int, int]:
        """Where the words around this one, of the first `count`, that are in its language begin and end."""
        language, first, stop = self.language_of(index), index, index + 1
        while first > 0 and self.language_of(first - 1) == language:
            first -= 1
        while stop < count and self.language_of(stop) == language:
            stop += 1
        return first, stop

    async def send_fixes(self, words: list[str], first: int, stop: int) -> None:
        """Send what the finders say about these words, which are all in one language."""
        times = self.transcript.times[first:stop]
        if len(times) != stop - first:
            return  # this engine does not say when words were spoken
        heard = [Heard(text, *time) for text, time in zip(words[first:stop], times)]
        for fix in await self.fixer.find(heard, self.language_of(first), self.own_words.words):
            fix = replace(fix, start=first + fix.start, stop=first + fix.stop, text=" ".join(fix.text.split()))
            if any(fix.start < sent.stop and sent.start < fix.stop for sent in self.fixes):
                continue
            self.fixes.append(fix)
            drawn = [{"text": text, "ink": await self.ink(text, index % VARIANTS, self.language_of(first))}
                     for index, text in enumerate(fix.text.split())]
            await self.socket.send_json({"type": "fix", "from": fix.start, "to": fix.stop, "text": fix.text,
                                         "sure": fix.is_sure, "reason": fix.reason, "words": drawn})

    def written(self, words: list[str]) -> list[Written]:
        """The settled words after the sure fixes."""
        fixes = {fix.start: fix for fix in self.fixes if fix.is_sure}
        seen = Counter()
        written, index = [], 0
        while index < len(words):
            stop = index + 1
            language = self.language_of(index)
            if fix := fixes.get(index):
                written += [Written(index, part, text, part % VARIANTS, language)
                            for part, text in enumerate(fix.text.split())]
                stop = fix.stop
            else:
                # The same seed as without harakat, so that the word keeps its form.
                written.append(Written(index, None, words[index], seen[words[index]] % VARIANTS, language))
            seen.update(words[index:stop])
            index = stop
        return written

    async def add_harakat(self, written: list[Written], newest: list[str]) -> None:
        """Send words again with harakat.

        They are read with their whole sentence so far, because that gives far better harakat. So words of this
        sentence may get other marks than before. Those are sent again only when a phrase ends or the speaker
        makes a pause, so that marks do not flicker. Older ones never change, except when a fix came later than
        their harakat.
        """
        ready = self.ready(written, len(newest))
        done = 0  # words that stand as they did last time
        while done < min(ready, len(self.marked)) and self.marked[done][0] == written[done]:
            done += 1
        if done == ready:
            return
        is_phrase = not newest or any(word.text.endswith(PHRASE_END) for word in written[done:ready])
        now = asyncio.get_running_loop().time()
        if not is_phrase and (now < self.next_harakat or len(self.audio) > BEHIND):
            return  # more words will come, or a pause
        ends = [i for i in range(1, done + 1) if written[i - 1].text.endswith(SENTENCE_END)]
        if done < len(self.marked):  # a late fix
            self.sentence = ends[-1] if ends else 0
        else:
            self.sentence = max([self.sentence, *ends])
        if done - self.sentence >= LONG_SENTENCE:
            self.sentence = done
        try:
            texts = await self.harakat.add([word.text for word in written[self.sentence:]] + newest)
        except Exception:
            log.exception("Harakat could not be added")
            self.marked[done:] = [(word, word.text) for word in written[done:ready]]  # they simply stay without
            return
        finished = asyncio.get_running_loop().time()
        self.next_harakat = finished + HARAKAT_REST * (finished - now)
        sent = dict(self.marked)
        fresh = list(zip(written[self.sentence:ready], texts))
        if not is_phrase:
            fresh = [(word, sent.get(word, text)) for word, text in fresh]
        self.marked[self.sentence:] = fresh
        await self.send_harakat([(word, text) for word, text in fresh if sent.get(word) != text])

    @staticmethod
    def ready(written: list[Written], newer: int) -> int:
        """How many words can get their harakat, when `newer` words come after them that may still change."""
        if not newer:
            return len(written)  # the speaker makes a pause, or is done
        ready = len(written) + min(0, newer - WORDS_AHEAD)
        return next((i for i in range(len(written), max(ready, 0), -1) if written[i - 1].text.endswith(PHRASE_END)),
                    max(ready, 0))

    async def send_harakat(self, words: list[tuple[Written, str]]) -> None:
        answer = []
        for word, text in words:
            # One at a time, because words that were just spoken wait for the same drawing thread.
            place = {"id": word.id} if word.part is None else {"id": word.id, "part": word.part}
            answer.append(place | {"text": text, "ink": await self.ink(text, word.seed)})
        if answer:
            await self.socket.send_json({"type": "harakat", "from": answer[0]["id"], "words": answer})

    async def ink(self, text: str, seed: int, language: str = ARABIC) -> dict | None:
        """The ink of one fixed or marked word, or None if it cannot be drawn."""
        if language not in self.hands:
            return None
        try:
            return await self.inker.reference(self.hands[language], text, seed)
        except Problem as problem:
            log.debug("No ink for a word: %s", problem)
        except Exception:
            log.exception("Drawing a word failed")
        return None
