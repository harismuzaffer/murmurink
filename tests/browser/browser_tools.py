"""Helpers shared by the browser tests."""
from playwright.sync_api import expect

# Most tests begin without harakat, and follow the speaker into other languages. Usual is the other way round.
CHOSEN = '{"version":2,"harakat":"off","notice":"on"}'
SWITCHES = f"""() => {{
  if (!localStorage.getItem("khatt-speech")) localStorage.setItem("khatt-speech", '{CHOSEN}');
}}"""


def wait_for_words(page, count):
    """Wait until this many words are on the page. (The page's own rules block wait_for_function.)"""
    page.locator("#writing .word").nth(count - 1).wait_for(state="attached", timeout=30000)


def open_more(page):
    """On a phone the controls that are seldom used are in the menu "More"."""
    if page.locator("#open-more").is_visible() and not page.locator("#more").is_visible():
        page.locator("#open-more").click()


def open_settings(page):
    """The menu with harakat, corrections, own words and the language of the buttons."""
    open_more(page)
    page.locator("#open-settings").click()


def show_in(page, language):
    """Change the language of the buttons."""
    open_settings(page)
    page.locator(f"#page-language label:has([value={language}])").click()
    expect(page.locator("#settings-menu")).to_be_hidden()


OWN = "#own-hands input"  # one for each saved handwriting, also while the menu is closed


def open_handwritings(page):
    """The menu with the handwritings, and the buttons to add and manage them."""
    open_more(page)
    page.locator("#hand-settings").click()


def add_button(page):
    """Opens the menu, and returns its button for a new handwriting."""
    open_handwritings(page)
    return page.locator("#add")


def choose_handwriting(page, name=None):
    """Choose the handwriting or style with this name; without a name the usual style."""
    open_handwritings(page)
    choices = page.locator("#hand-menu label")
    if name:
        choices.filter(has_text=name).click()
    else:
        page.locator("#ready-styles label").first.click()
    close_menus(page)


def chosen_handwriting(page):
    """The id of the saved handwriting in use, or None."""
    kind, value = page.locator("#hand-menu input:checked").get_attribute("value").split(":")
    return value if kind == "hand" else None


def wait_until_still(page):
    """The menus of a phone slide in."""
    page.evaluate("Promise.all(document.getAnimations().map((one) => one.finished.catch(() => {})))")


def close_menus(page):
    """The menus "Handwriting", "Paper" and "Settings" lie over "More" on a phone, and Escape closes one at a time."""
    page.keyboard.press("Escape")
    if page.locator("#open-more").is_visible() and page.locator("#more").is_visible():
        page.keyboard.press("Escape")
