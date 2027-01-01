"""Real handwritten pages for the browser tests.

They come from the KHATT set, which may be used for research but not passed on. They stay in
experiments/, and so do pictures made from them: set KHATT_SHOTS to a folder outside the project.
"""
import os
import time
from pathlib import Path

import pytest

from browser_tools import add_button

KHATT = Path(__file__).resolve().parents[2] / "experiments" / "handwriting" / "data" / "khatt"
PAGE = "AHTD3A0315_Para4"
LEARNING_LIMIT = 240  # seconds; about a minute on a calm machine

needs_written_pages = pytest.mark.skipif(
    not KHATT.exists() or "KHATT_SHOTS" not in os.environ,
    reason="needs the KHATT pages, and KHATT_SHOTS for the pictures")


def written_page(name=PAGE):
    """The picture and the text of a page."""
    text = (KHATT / "txt" / "proc_text" / f"{name}.txt").read_bytes().decode("cp1256").replace("#", "")
    return KHATT / "img" / "proc_images" / f"{name}.jpg", text


def upload(page, picture, text=None):
    """Choose a picture in the open dialog and start learning. Without a text, Murmurink reads the page itself."""
    page.locator("#photos").set_input_files(picture)
    if text:
        page.get_by_label("This page says").select_option(label="Something else")
        page.get_by_label("Type exactly").fill(text)
    page.get_by_role("button", name="Learn my handwriting").click()


def watch_progress(page):
    """Wait for the preview; returns the (seconds, progress) steps that were shown."""
    began, steps = time.monotonic(), []
    sample = page.locator("#sample .word img")
    problem = page.locator("#add-dialog .problem")
    while sample.count() < 14:
        assert time.monotonic() - began < LEARNING_LIMIT
        assert problem.inner_text() == ""
        value = page.evaluate("document.querySelector('#learning-step progress').value")
        if not steps or value != steps[-1][1]:
            steps.append((round(time.monotonic() - began, 1), round(value, 2)))
        page.wait_for_timeout(100)
    return steps


def save_learned(page, name):
    """Save the handwriting in the preview."""
    page.get_by_label("Name").fill(name)
    page.get_by_role("button", name="Save", exact=True).click()
    page.locator("#message", has_text=name).wait_for()


def learn_real_hand(page):
    """Add a real person's handwriting and choose it."""
    add_button(page).click()
    upload(page, *written_page())
    watch_progress(page)
    save_learned(page, "Real hand")
