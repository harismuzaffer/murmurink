"""A dictation of which a test decides every message, following "Layout, editing, harakat and languages" in
docs/ARCHITECTURE.md. Everything else on the page still talks to the real server.
"""
import json

from playwright.sync_api import expect

HARAKAT = dict.fromkeys(map(ord, "\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0670"))


def with_harakat(word):
    """A fatha after every Arabic letter: wrong Arabic, but a longer word with the same letters."""
    return "".join(letter + "\u064e" if "\u0621" <= letter <= "\u064a" else letter for letter in word)


class Speaker:
    """Takes the place of the speech engine for one page."""

    def __init__(self, page, languages=("ar",), harakat=False, fixes=False, own_words=(), notice=False, hands=("ar",),
                 is_new=False):
        """`is_new`: with the switches as somebody finds them who was never here."""
        self.page = page
        self.socket = None
        self.starts = []  # the start messages
        self.words = []
        self.asked = []  # the words of each POST /api/harakat
        self.own_words = [{"text": word, "heard": []} for word in own_words]
        abilities = {"languages": list(languages), "harakat": harakat, "hands": list(hands)} | ({"fixes": True} if fixes else {})
        abilities |= {"notice": True} if notice else {}
        page.route("**/api/abilities", lambda route: route.fulfill(json=abilities))
        page.route("**/api/words", self.answer_words)
        page.route("**/api/harakat", self.answer_harakat)
        page.route_web_socket("**/ws/dictate*", self.connect)
        if is_new:
            page.evaluate("""localStorage.setItem('khatt-speech', '{"version":2}')""")  # nothing chosen
        page.reload()
        expect(page.locator(".typing")).to_be_editable()

    def answer_harakat(self, route):
        words = json.loads(route.request.post_data)["words"]
        self.asked.append(words)
        route.fulfill(json={"words": [with_harakat(word) for word in words]})

    def answer_words(self, route):
        if route.request.method == "PUT":
            self.own_words = json.loads(route.request.post_data)["words"]
        route.fulfill(json={"words": self.own_words})

    def connect(self, socket):
        self.socket = socket
        socket.on_message(self.receive)

    def receive(self, message):
        if isinstance(message, bytes):
            return
        content = json.loads(message)
        if content["type"] == "start":
            self.words = []
            self.starts.append(content)
        else:
            for word in self.words:
                word["settled"] = True
            self.send(final=True)

    def start(self):
        """Press the button, and be ready to say something."""
        count = len(self.starts)
        self.page.locator("#speak").click()
        expect(self.page.locator("#speak")).to_have_attribute("data-state", "listening")
        while len(self.starts) == count:
            self.page.wait_for_timeout(20)

    def stop(self):
        self.page.locator("#speak").click()
        expect(self.page.locator("#speak")).to_have_attribute("data-state", "idle")

    def say(self, text, unsettled=0, inks=None, language=None):
        """Add words. All words are settled but the last `unsettled` ones. With a language they are marked as noticed."""
        for i, word in enumerate(text.split()):
            told = {"language": language} if language else {}
            self.words.append({"text": word, "ink": inks[i] if inks else None} | told)
        self.settle(unsettled)

    def correct(self, text, unsettled, language=None):
        """Write the words that are not settled yet differently; the recogniser may join or split them."""
        self.words = [word for word in self.words if word["settled"]]
        self.say(text, unsettled, language=language)

    def settle(self, unsettled=0):
        """Send all words, of which the last ones may still change."""
        for i, word in enumerate(self.words):
            word |= {"id": i, "settled": i < len(self.words) - unsettled}
        self.send()

    def send(self, final=False):
        message = {"type": "text", "settled_from": 0, "words": self.words, "final": final}
        if self.words and "language" in self.words[-1]:
            message["language"] = self.words[-1]["language"]
        self.socket.send(json.dumps(message))
        self.page.wait_for_timeout(60)  # two frames

    def add_harakat(self, first, last):
        """Harakat for these settled words, by their number."""
        words = [{"id": i, "text": with_harakat(self.words[i]["text"]), "ink": None} for i in range(first, last + 1)]
        self.send_harakat(words)

    def send_harakat(self, words):
        self.socket.send(json.dumps({"type": "harakat", "from": words[0]["id"], "words": words}))
        self.page.wait_for_timeout(60)

    def fix(self, first, end, text, sure=True, inks=None, reason="phrase"):
        """Another text for the settled words from number `first` up to `end`; an empty one removes them."""
        words = [{"text": word, "ink": inks[i] if inks else None} for i, word in enumerate(text.split())]
        self.socket.send(json.dumps({
            "type": "fix", "from": first, "to": end, "text": text, "sure": sure, "reason": reason, "words": words}))
        self.page.wait_for_timeout(60)

    def add_harakat_to_fix(self, first, text):
        """Harakat for the words of a sure fix that starts at word `first`."""
        words = [{"id": first, "part": i, "text": with_harakat(word), "ink": None} for i, word in enumerate(text.split())]
        self.send_harakat(words)


# --- What is on the page

def field_text(page):
    """The text as the keyboard sees it: without words that may still change."""
    return page.locator(".typing").input_value()


def shown_lines(page):
    """The words on the page, line by line; titles start with "# "."""
    return page.evaluate("""() => [...document.querySelectorAll('#writing .line')].map((line) =>
      (line.classList.contains('title') ? '# ' : '')
      + [...line.querySelectorAll('.word')].map((word) => word.dataset.text).join(' '))""")


def kept_text(page):
    """The text in the browser's storage, once it has been stored."""
    page.wait_for_timeout(600)
    return page.evaluate("""() => {
      const key = sessionStorage.getItem('khatt-text');
      return localStorage.getItem(key) ?? '';
    }""")


def selection(page):
    return tuple(page.evaluate("(() => { const f = document.querySelector('.typing');"
                               " return [f.selectionStart, f.selectionEnd] })()"))


def write(page, text):
    """Type a text on the empty page; "\\n" is the Enter key."""
    page.locator("#writing").click()
    for i, line in enumerate(text.split("\n")):
        if i:
            page.keyboard.press("Enter")
        page.keyboard.type(line)


def press(page, name):
    """One of the layout buttons."""
    page.locator("#layout-tools").get_by_role("button", name=name, exact=True).click()


def paste(page, text):
    """Paste with the keyboard what another program has copied, there with formatting."""
    page.evaluate("""(text) => {
      const field = document.querySelector('.typing');
      const place = [field.selectionStart, field.selectionEnd];
      const other = document.createElement('input');
      other.value = 'x';
      other.addEventListener('copy', (event) => {
        event.preventDefault();
        event.clipboardData.setData('text/plain', text);
        event.clipboardData.setData('text/html', '<b>wrong</b>');
        setTimeout(() => { other.remove(); field.focus(); field.setSelectionRange(...place); });
      });
      document.body.append(other);
      other.select();
    }""", text)
    page.keyboard.press("Control+c")
    expect(page.locator(".typing")).to_be_focused()
    page.keyboard.press("Control+v")


def word_at(page, number):
    return page.locator("#writing .word").nth(number)


# Gives every word element a number, to see later which elements are still the same.
MARK_WORDS = """() => document.querySelectorAll('#writing .word').forEach((word, i) => { word.number = i })"""
SAME_WORDS = """() => [...document.querySelectorAll('#writing .word')].map((word) => word.number ?? null)"""
