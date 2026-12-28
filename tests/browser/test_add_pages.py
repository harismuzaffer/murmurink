"""Adding pages to a saved handwriting, as the user sees it."""
import json

import pytest
from PIL import Image, ImageDraw
from playwright.sync_api import expect

from browser_tools import open_more
from test_page import WRITERS, add_handwriting, shoot, speak
from test_safety import open_tab


@pytest.fixture
def photos(tmp_path):
    """New pages. `good` ones differ in size, so that the stand-in picks another font for some of them."""
    paths = []
    for number in range(8):
        page = Image.new("L", (900 + 10 * number, 1200), "white")
        ImageDraw.Draw(page).line((100, 100, 700, 100 + 50 * number), fill="black", width=9)
        paths.append(tmp_path / f"good_{number}.png")
        page.save(paths[-1])
    return paths


def open_add_pages(page, name="My pen"):
    page.get_by_role("button", name="Manage").click()
    page.get_by_role("button", name=f"Add pages: {name}").click()


def learn_more(page, *paths):
    """Choose photos in the open window and wait for the preview."""
    page.locator("#photos").set_input_files(paths)
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)


def pictures(page):
    """The addresses of the ink on the page."""
    return page.evaluate("[...document.querySelectorAll('#writing img')].map((picture) => picture.src)")


def folder(server):
    [found] = (server.data / "handwritings").iterdir()
    return found


def test_add_pages_and_replace(page, server, photos):
    add_handwriting(page)
    speak(page)
    old = pictures(page)
    files = {path.name: path.read_bytes() for path in folder(server).iterdir()}
    page.get_by_role("button", name="Manage").click()
    expect(page.locator("#saved")).to_contain_text("Pages: 1")
    shoot(page, "desktop_manage")
    page.get_by_role("button", name="Add pages: My pen").click()
    expect(page.locator("#add-dialog h2")).to_have_text("Add pages to “My pen”")
    expect(page.locator("#improving")).to_contain_text("Pages saved: 1. New pages you can add: 7.")
    page.locator("#photos").set_input_files(photos[:2])
    expect(page.locator("#pages li").first).to_contain_text("Page 2")
    shoot(page, "desktop_add_pages")
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#learning-message")).to_contain_text("saved and the new pages")
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    expect(page.locator("#old-sample .word img")).to_have_count(14)
    expect(page.get_by_role("button", name="Keep the old one")).to_be_focused()
    expect(page.locator("#new-name")).to_be_hidden()
    shoot(page, "desktop_compare")
    assert {path.name: path.read_bytes() for path in folder(server).iterdir()} == files
    assert pictures(page) == old
    page.get_by_role("button", name="Use the new version").click()
    expect(page.locator("#message")).to_have_text("“My pen” now uses 3 pages.")
    page.wait_for_timeout(500)  # the new ink replaces the old in place
    new = pictures(page)
    assert len(new) == len(old) and not set(new) & set(old)
    assert len(json.loads((folder(server) / "meta.json").read_text())["texts"]) == 3
    assert (folder(server) / "page_1.png").read_bytes() == files["page_1.png"]
    page.reload()
    expect(page.locator("#writing .word img")).to_have_count(len(new))
    assert pictures(page) == new


def test_keep_the_old_version(page, server, photos):
    add_handwriting(page)
    speak(page)
    old = pictures(page)
    open_add_pages(page)
    learn_more(page, photos[0])
    page.keyboard.press("Enter")  # the button that is focused keeps the old version
    expect(page.locator("#add-dialog")).to_be_hidden()
    assert pictures(page) == old
    open_add_pages(page)
    expect(page.locator("#improving")).to_contain_text("Pages saved: 1.")
    expect(page.locator("#pages li")).to_have_count(1)  # the photo stays for another try
    page.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Add my handwriting").click()
    expect(page.locator("#pages li")).to_have_count(0)  # but not for another handwriting
    expect(page.locator("#add-dialog h2")).to_have_text("Add my handwriting")
    expect(page.locator("#improving")).to_be_hidden()


def test_limits_and_page_numbers(page, server, photos, tmp_path):
    add_handwriting(page)
    open_add_pages(page)
    problem = page.locator("#add-dialog .problem")
    page.locator("#photos").set_input_files(photos)
    expect(problem).to_have_text("At most 7 new pictures fit, because a handwriting holds 8 pages in all.")
    blank = tmp_path / "blank.png"
    Image.new("L", (1200, 900), "white").save(blank)
    page.locator("#photos").set_input_files([photos[0], blank])
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(problem).to_contain_text("Page 3: No handwriting was found", timeout=10000)
    page.get_by_role("button", name="Remove: Page 3").click()
    learn_more(page, *photos[1:7])
    page.get_by_role("button", name="Use the new version").click()
    expect(page.locator("#message")).to_contain_text("8 pages")
    page.get_by_role("button", name="Manage").click()
    page.get_by_role("button", name="Add pages: My pen").click()
    expect(page.locator("#manage-dialog .problem")).to_contain_text("already has 8 pages")


def test_without_its_photos(page, server):
    add_handwriting(page)
    (folder(server) / "page_1.png").unlink()
    page.get_by_role("button", name="Manage").click()
    page.get_by_role("button", name="Add pages: My pen").click()
    expect(page.locator("#manage-dialog .problem")).to_contain_text("photos of this handwriting are not stored here")
    shoot(page, "desktop_photos_missing")


def test_cancel_and_closing_the_window_while_learning(page, server, photos):
    add_handwriting(page)
    files = {path.name: path.read_bytes() for path in folder(server).iterdir()}
    open_add_pages(page)
    page.locator("#photos").set_input_files(photos[0])
    page.get_by_role("button", name="Learn my handwriting").click()
    page.get_by_role("button", name="Cancel").click()
    expect(page.locator("#pages li")).to_have_count(1)
    page.get_by_role("button", name="Learn my handwriting").click()
    expect(page.locator("#learning-step")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#add-dialog")).to_be_hidden()
    speak(page, 5)  # nothing is learning any more
    assert {path.name: path.read_bytes() for path in folder(server).iterdir()} == files


def test_changes_in_another_tab(page, server, photos):
    add_handwriting(page)
    speak(page)
    other = open_tab(page)
    open_add_pages(page)
    learn_more(page, photos[0])
    other.get_by_role("button", name="Manage").click()
    other.get_by_role("button", name="Rename: My pen").click()
    other.keyboard.type("Blue pen")
    other.keyboard.press("Enter")
    expect(other.get_by_role("button", name="Rename: Blue pen")).to_be_focused()
    other.get_by_role("button", name="Close").click()
    page.get_by_role("button", name="Use the new version").click()
    expect(page.locator("#message")).to_contain_text("“Blue pen” now uses 2 pages.")
    # The other tab hears about the new version when it opens the list.
    other.get_by_role("button", name="Manage").click()
    expect(other.locator("#saved")).to_contain_text("Pages: 2")
    other.get_by_role("button", name="Close").click()

    open_add_pages(page, "Blue pen")
    learn_more(page, photos[1])
    other.get_by_role("button", name="Manage").click()
    other.get_by_role("button", name="Delete: Blue pen").click()
    other.get_by_role("button", name="Delete", exact=True).click()
    expect(other.locator("#saved")).to_contain_text("No handwriting is saved yet")
    page.get_by_role("button", name="Use the new version").click()
    expect(page.locator("#add-dialog .problem")).to_contain_text("no longer exists")
    page.errors = [error for error in page.errors if "404" not in error]


def test_by_keyboard_in_arabic_on_a_phone(page, photos):
    add_handwriting(page, "خطي")
    page.set_viewport_size({"width": 375, "height": 720})
    open_more(page)
    page.get_by_role("button", name="العربية").click()
    open_more(page)
    page.get_by_role("button", name="إدارة").focus()
    page.keyboard.press("Enter")
    add = page.get_by_role("button", name="أضف صفحات: خطي")
    expect(add).to_be_visible()
    shoot(page, "phone_manage_arabic")
    while not add.evaluate("(button) => button === document.activeElement"):
        page.keyboard.press("Tab")
    page.keyboard.press("Enter")
    expect(page.locator("#improving")).to_contain_text("الصفحات المحفوظة: ١. ما يمكنك إضافته: ٧.")
    page.locator("#photos").set_input_files(photos[0])
    shoot(page, "phone_add_pages_arabic")
    assert page.evaluate("document.querySelector('#add-dialog').scrollWidth <= document.querySelector('#add-dialog').clientWidth")
    page.locator("#learn").focus()
    page.keyboard.press("Enter")
    expect(page.locator("#sample .word img")).to_have_count(14, timeout=20000)
    shoot(page, "phone_compare_arabic")
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Enter")
    expect(page.locator("#message")).to_have_text("أصبح «خطي» يعتمد على ٢ من الصفحات.")
