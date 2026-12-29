"""No spoken word, and no choice of the user, may get lost."""
import pytest
from playwright.sync_api import expect

from browser_tools import choose_handwriting, chosen_handwriting, show_in, wait_for_words
from test_page import STOPPED, add_handwriting, speak

KEEP_STREAM = """() => {
  const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async (wish) => (window.stream = await real(wish));
}"""
# What the browser does when the device disappears.
UNPLUG = """() => stream.getAudioTracks()[0].dispatchEvent(new Event("ended"))"""


def texts(page):
    """The words on the page."""
    return page.evaluate("[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text)")


def test_the_last_chosen_handwriting_wins(page):
    speak(page)
    add_handwriting(page, "Slow")
    slow = chosen_handwriting(page)
    add_handwriting(page, "Quick")
    quick = chosen_handwriting(page)
    page.evaluate("""(slow) => {
      const real = window.fetch;
      window.fetch = async (path, options) => {
        if (path.includes(slow)) await new Promise((resolve) => setTimeout(resolve, 1000));
        return real(path, options);
      };
    }""", slow)
    choose_handwriting(page, "Slow")
    choose_handwriting(page, "Quick")
    page.wait_for_timeout(1500)
    sources = page.evaluate("[...document.querySelectorAll('#writing img')].map((picture) => picture.src)")
    assert sources and all(quick in source for source in sources)
    choose_handwriting(page, "Slow")
    choose_handwriting(page)
    page.wait_for_timeout(1500)
    expect(page.locator("#writing img")).to_have_count(0)


@pytest.mark.environment(FINISH_SECONDS="17")
def test_slow_last_words_are_waited_for(page):
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 6)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_contain_text("Writing your last words")
    expect(page.locator("#message")).to_have_text(STOPPED, timeout=25000)


@pytest.mark.environment(FINISH_SECONDS="28")
def test_stuck_engine_does_not_hold_the_page(page):
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 6)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_contain_text("your last words may be missing", timeout=25000)
    before = len(texts(page))
    assert before >= 6
    expect(page.get_by_role("button", name="Copy text")).to_be_enabled()
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, before + 2)


def test_unplugged_microphone_keeps_the_last_words(page):
    sent = []
    page.on("websocket", lambda socket: socket.on("framesent", sent.append))
    page.evaluate(KEEP_STREAM)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 6)
    page.evaluate(UNPLUG)
    expect(page.locator("#message")).to_contain_text("The microphone was disconnected")
    expect(page.locator("#speak")).to_have_accessible_name("Start speaking")  # the last sound is sent after the message
    assert sent[-1] == '{"type":"stop"}'
    assert page.locator(".word.newest").count() == 0
    speak(page, 9)  # and the user can go on


def test_text_survives_a_reload_until_it_is_cleared(page):
    add_handwriting(page)
    speak(page)
    before = texts(page)
    page.reload()
    expect(page.locator("#writing .word img")).to_have_count(len(before))
    assert texts(page) == before
    page.locator("#writing .word").nth(0).click()
    page.keyboard.type("تحية")
    page.keyboard.press("Enter")
    page.reload()  # at once: the change must be stored even if the page is left right away
    expect(page.locator("#writing .word").nth(0)).to_have_attribute("data-text", "تحية")
    page.get_by_role("button", name="Clear").click()
    page.reload()
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()
    assert texts(page) == []


def test_text_survives_a_reload_while_speaking(page):
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 8)
    before = texts(page)
    page.reload()
    wait_for_words(page, 6)
    assert texts(page)[:5] == before[:5]


def test_undo_after_a_new_choice_uses_the_new_handwriting(page):
    speak(page)
    add_handwriting(page, "First")
    expect(page.locator("#writing .word img").first).to_be_visible()
    page.get_by_role("button", name="Clear").click()
    choose_handwriting(page)
    # Choosing leaves the message, and with it Undo, in place.
    page.get_by_role("button", name="Undo", exact=True).click()
    expect(page.locator("#writing .word").first).to_be_visible()
    expect(page.locator("#writing img")).to_have_count(0)


@pytest.mark.parametrize("fault", [
    'window.AudioContext = function () { throw new Error("no sound device"); }',
    'AudioContext.prototype.createMediaStreamSource = function () { throw new Error("no sound"); }',
])
def test_microphone_is_released_when_its_sound_cannot_be_read(page, fault):
    page.evaluate("""() => {
      window.streams = [];
      const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = async (wish) => { streams.push(await real(wish)); return streams[0]; };
    }""")
    page.evaluate(f"() => {{ {fault} }}")
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#message")).to_contain_text("The microphone could not be started")
    assert page.evaluate("streams.every((stream) => stream.getAudioTracks()[0].readyState === 'ended')")
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()


def test_time_spent_on_the_permission_question_is_not_silence(page):
    page.evaluate("""() => {
      const real = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
      navigator.mediaDevices.getUserMedia = async (wish) => {
        await new Promise((resolve) => setTimeout(resolve, 6000)); // the user reads the question
        const stream = await real(wish);
        stream.getAudioTracks()[0].enabled = false; // and says nothing yet
        return stream;
      };
    }""")
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#message")).to_contain_text("Listening", timeout=9000)
    page.wait_for_timeout(2500)
    expect(page.locator("#message")).to_contain_text("Listening")
    expect(page.locator("#message")).to_contain_text("cannot hear you", timeout=5000)


@pytest.mark.environment(INK_SECONDS="0.5")
def test_late_ink_arrives_after_the_microphone_is_lost(page):
    add_handwriting(page)
    page.evaluate(KEEP_STREAM)
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 8)
    page.evaluate(UNPLUG)
    expect(page.locator("#message")).to_contain_text("The microphone was disconnected")
    count = page.locator("#writing .word").count()
    assert page.locator("#writing img").count() < count, "all ink is there already, so this tests nothing"
    expect(page.locator("#writing img")).to_have_count(count, timeout=15000)


def test_start_pressed_before_the_handwritings_are_known(page):
    add_handwriting(page)
    page.add_init_script("""
      const real = window.fetch;
      window.fetch = async (path, options) => {
        if (path === "/api/handwritings") await new Promise((resolve) => setTimeout(resolve, 1500));
        return real(path, options);
      };
    """)
    page.reload()
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 6)
    page.get_by_role("button", name="Stop").click()
    expect(page.locator("#message")).to_have_text(STOPPED)
    expect(page.locator("#writing img")).to_have_count(page.locator("#writing .word").count())


def open_tab(page):
    """Another tab of the same browser."""
    tab = page.context.new_page()
    tab.goto(page.url)
    return tab


def test_tabs_keep_their_own_text(page):
    speak(page, 6)
    first = texts(page)
    other = open_tab(page)
    other.wait_for_timeout(500)
    assert texts(other) == []  # the first tab still has its text
    speak(other, 9)
    second = texts(other)
    page.reload()
    wait_for_words(page, len(first))
    assert texts(page) == first
    page.get_by_role("button", name="Clear").click()
    other.reload()
    wait_for_words(other, len(second))
    assert texts(other) == second


def test_new_tab_takes_over_the_text_of_a_closed_one(page):
    other = open_tab(page)
    speak(other, 6)
    before = texts(other)
    other.wait_for_timeout(700)  # the text is stored twice a second
    other.close()
    newest = open_tab(page)
    wait_for_words(newest, len(before))
    assert texts(newest) == before
    assert texts(page) == []


def test_text_stored_by_the_previous_version_is_found(page):
    page.evaluate("localStorage.setItem('khatt-text', 'نص قديم')")
    newer = open_tab(page)
    wait_for_words(newer, 2)
    assert texts(newer) == ["نص", "قديم"]


def test_full_storage_does_not_block_the_choice(page):
    speak(page, 6)
    add_handwriting(page)
    page.evaluate("""() => {
      Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); };
    }""")
    choose_handwriting(page)
    expect(page.locator("#writing img")).to_have_count(0)
    choose_handwriting(page, "My pen")
    expect(page.locator("#writing img")).to_have_count(page.locator("#writing .word").count())
    expect(page.locator("#message")).to_contain_text("could not remember the choice")


def test_page_works_without_storage(page):
    page.add_init_script("""
      for (const store of ["localStorage", "sessionStorage"]) {
        Object.defineProperty(window, store, { get() { throw new DOMException("blocked", "SecurityError"); } });
      }
    """)
    page.reload()
    speak(page, 6)
    expect(page.locator("#message")).to_contain_text("could not store your text")
    show_in(page, "ar")
    expect(page.locator("#speak-label")).to_have_text("ابدأ الكلام")
