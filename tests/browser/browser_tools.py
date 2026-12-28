"""Helpers shared by the browser tests."""


def wait_for_words(page, count):
    """Wait until this many words are on the page. (The page's own rules block wait_for_function.)"""
    page.locator("#writing .word").nth(count - 1).wait_for(state="attached", timeout=30000)


def open_more(page):
    """On a phone the controls that are seldom used are in the menu "More"."""
    if page.locator("#open-more").is_visible() and not page.locator("#more").is_visible():
        page.locator("#open-more").click()


def wait_until_still(page):
    """The menus of a phone slide in."""
    page.evaluate("Promise.all(document.getAnimations().map((one) => one.finished.catch(() => {})))")


def close_menus(page):
    """The menus "Speech" and "Page" lie over "More" on a phone, and Escape closes one at a time."""
    page.keyboard.press("Escape")
    if page.locator("#open-more").is_visible() and page.locator("#more").is_visible():
        page.keyboard.press("Escape")
