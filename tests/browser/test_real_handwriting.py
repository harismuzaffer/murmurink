"""The whole flow with the real parts: a handwritten page in, dictated speech out in that writing."""
import time
from pathlib import Path

import pytest
from PIL import Image
from playwright.sync_api import expect

from test_page import BASELINES, WATCH_SETTLED, shoot
from test_real_speech import CLIPS, PLAY
from written_pages import learn_real_hand, needs_written_pages, save_learned, upload, watch_progress, written_page

pytestmark = [pytest.mark.real_parts, needs_written_pages]


def test_dictate_in_a_learned_hand(page):
    page.get_by_role("button", name="Add my handwriting").click()
    shoot(page, "hand_dialog")
    upload(page, written_page()[0])  # the photo is all that a user has to give
    steps = watch_progress(page)
    print("\nlearning progress (seconds, share):", steps)
    shoot(page, "hand_preview")
    save_learned(page, "Writer 315")

    page.route("**/clip.wav", lambda route: route.fulfill(path=CLIPS / "natural.wav", content_type="audio/wav"))
    page.reload()  # the saved handwriting must also work after a restart of the page
    page.evaluate(PLAY)
    page.evaluate(WATCH_SETTLED)
    page.get_by_role("button", name="Start speaking").click()
    page.wait_for_timeout(28_000)
    shoot(page, "hand_live")
    page.get_by_role("button", name="Stop").click()
    page.get_by_role("button", name="Start speaking").wait_for(timeout=15_000)
    expect(page.locator("#writing .word img")).to_have_count(page.locator("#writing .word").count())
    assert page.evaluate("problems") == []
    lines = sorted({round(baseline) for baseline in page.evaluate(BASELINES)})
    print("baselines:", lines)
    shoot(page, "hand_final")
    page.set_viewport_size({"width": 375, "height": 720})
    page.wait_for_timeout(300)
    shoot(page, "hand_phone")


def test_add_a_page_to_a_learned_hand(page, server):
    """A second page by the same writer, read by Khatt itself, then the comparison and the new version."""
    learn_real_hand(page)
    [folder] = (server.data / "handwritings").iterdir()
    first_page = (folder / "page_1.png").read_bytes()
    page.get_by_role("button", name="Manage").click()
    page.get_by_role("button", name="Add pages: Real hand").click()
    began = time.monotonic()
    upload(page, written_page("AHTD3A0315_Para1")[0])
    watch_progress(page)
    print(f"\nlearning from both pages took {time.monotonic() - began:.0f} s")
    expect(page.locator("#old-sample .word img")).to_have_count(14)
    page.wait_for_timeout(500)
    shoot(page, "hand_compare")
    page.get_by_role("button", name="Use the new version").click()
    expect(page.locator("#message")).to_have_text("“Real hand” now uses 2 pages.")
    assert (folder / "page_1.png").read_bytes() == first_page
    page.reload()
    page.get_by_role("button", name="Manage").click()
    expect(page.locator("#saved")).to_contain_text("Pages: 2")


def pictures_that_are_not_pages(folder):
    """A blank sheet, and two photos that come with Fedora."""
    blank = folder / "blank.png"
    Image.new("L", (1600, 1200), 245).save(blank)
    photos = Path("/usr/share/backgrounds/fedora-workstation")
    return [blank, photos / "futurecity_dark.webp", photos / "montclair_light.webp"]


def test_unusable_pages(page, tmp_path):
    handwritten, _ = written_page()
    wrong_text = "هذا نص آخر لا علاقة له بالصفحة المكتوبة ولا بكلماتها " * 5
    cases = [(picture, None) for picture in pictures_that_are_not_pages(tmp_path)] + [(handwritten, wrong_text)]
    page.get_by_role("button", name="Add my handwriting").click()
    problem = page.locator("#add-dialog .problem")
    answers = []
    for picture, says in cases:
        began = time.monotonic()
        upload(page, picture, says)
        expect(problem).to_contain_text("Page 1:", timeout=120_000)
        answers.append(problem.inner_text())
        print(f"\n{picture.name}: {answers[-1]} ({time.monotonic() - began:.0f} s)")
        page.get_by_role("button", name="Remove: Page 1").click()
    assert "No handwriting was found" in answers[0]
    for answer in answers[1:3]:
        assert "does not look like" in answer or "could not read" in answer
    assert "does not match its text" in answers[3]
