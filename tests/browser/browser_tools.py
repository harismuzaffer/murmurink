"""Helpers shared by the browser tests."""


def wait_for_words(page, count):
    """Wait until this many words are on the page. (The page's own rules block wait_for_function.)"""
    page.locator("#writing .word").nth(count - 1).wait_for(state="attached", timeout=30000)
