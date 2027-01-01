"""The login page in a real Firefox: logging in, invitations and new passwords, in both languages."""
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from murmurink.accounts import Accounts

PASSWORD = "three green lamps"
SHOTS = Path(__file__).parent / "screenshots"


@pytest.fixture
def server(tmp_path, request):
    """The small app of the account tests, with the real login page."""
    # `import conftest` could bring that of another folder, depending on which tests run.
    tools = request.config.pluginmanager.get_plugin(str(Path(__file__).with_name("conftest.py")))
    (tmp_path / "data").mkdir()
    server = tools.Server(tmp_path / "data", "tests.accounts.small_app", {})
    yield server
    server.stop()


@pytest.fixture
def accounts(server):
    """The same accounts as the server's, as the command line opens them while it runs."""
    accounts = Accounts(server.data)
    yield accounts
    accounts.close()


@pytest.fixture
def sara(accounts):
    accounts.join(accounts.invite(owner=True).token, "Sara", PASSWORD)


def shoot(page, name):
    SHOTS.mkdir(exist_ok=True)
    page.screenshot(path=SHOTS / f"login-{name}.png")


def fill(page, password=PASSWORD, name=None):
    if name:
        page.get_by_label("Name", exact=True).fill(name)
    page.locator("#password").fill(password)
    page.keyboard.press("Enter")


def test_log_in_with_the_keyboard_only(page, server, sara):
    expect(page).to_have_url(f"{server.address}/login")
    expect(page.locator("#name")).to_be_focused()
    page.keyboard.type("sara")
    page.keyboard.press("Tab")
    page.keyboard.type(PASSWORD)
    page.keyboard.press("Tab")
    expect(page.locator("#show")).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.locator("#send")).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.locator("#who")).to_have_text("Sara")
    page.goto(f"{server.address}/login")
    expect(page.locator("#who")).to_have_text("Sara")  # nothing to do on the login page


def test_mistakes_are_explained(page, sara):
    page.locator("#send").click()
    expect(page.get_by_role("alert")).to_have_text("Type your name.")
    expect(page.locator("#name")).to_be_focused()
    fill(page, "", "Sara")
    expect(page.get_by_role("alert")).to_have_text("Type your password.")
    fill(page, "wrong password")
    expect(page.get_by_role("alert")).to_have_text("This name and password do not belong together.")
    expect(page.locator("#password")).to_be_focused()
    expect(page.locator("#password")).to_have_attribute("aria-invalid", "true")
    expect(page.locator("#password")).to_have_accessible_description("This name and password do not belong together.")
    shoot(page, "wrong")
    page.locator("#language").click()
    expect(page.get_by_role("alert")).to_have_text("الاسم وكلمة المرور غير متطابقين.")
    page.locator("#language").click()
    fill(page)
    expect(page.locator("#who")).to_have_text("Sara")


def test_too_many_tries(page, sara):
    for _ in range(11):
        fill(page, "wrong password", "Sara")
        expect(page.locator("#send")).to_have_attribute("aria-disabled", "false")
        expect(page.get_by_role("alert")).not_to_be_empty()
    expect(page.get_by_role("alert")).to_have_text(re.compile(r"Too many tries\. Wait \d+ (minutes?|seconds?), then"))


@pytest.mark.parametrize("language, width", [("en", 1280), ("ar", 1280), ("en", 375), ("ar", 375)])
def test_invitation(page, server, accounts, language, width):
    page.set_viewport_size({"width": width, "height": 720})
    if language == "ar":
        page.locator("#language").click()
    asked = []
    page.on("request", lambda request: asked.append(request.url + str(request.headers)))
    token = accounts.invite().token
    page.goto(f"{server.address}/login#invite={token}")  # in the tab that shows the login already
    heading = {"en": "Welcome to Murmurink", "ar": "أهلًا بك في Murmurink"}[language]
    expect(page.get_by_role("heading", name=heading)).to_be_focused()
    assert page.url == f"{server.address}/login#invite"
    assert page.evaluate("[document.documentElement.scrollWidth, document.documentElement.dir]") == [
        width, "rtl" if language == "ar" else "ltr"]
    expect(page.locator("#password")).to_have_attribute("autocomplete", "new-password")
    shoot(page, f"invitation-{language}-{width}")
    page.locator("#name").fill("سارة")
    fill(page, "short")
    expect(page.get_by_role("alert")).not_to_be_empty()
    fill(page)
    expect(page.locator("#who")).to_have_text("سارة")
    assert asked and not any(token in one for one in asked)
    assert accounts.open_links() == []


def test_a_link_that_is_over(page, server, accounts):
    link = accounts.invite()
    accounts.withdraw(link.id)
    page.goto(f"{server.address}/login#invite={link.token}")
    expect(page.get_by_role("alert")).to_contain_text("This link does not work any more.")
    expect(page.get_by_role("heading")).to_have_text("Log in")


def test_reload_asks_for_the_link_again(page, server, accounts):
    page.goto(f"{server.address}/login#invite={accounts.invite().token}")
    expect(page.get_by_role("heading")).to_have_text("Welcome to Murmurink")
    page.reload()
    expect(page.get_by_role("alert")).to_contain_text("Open your link again")


def test_new_password(page, server, accounts, sara):
    link = accounts.reset_link(accounts.find_name("Sara").id)
    page.goto(f"{server.address}/login#reset={link.token}")
    expect(page.locator("#intro")).to_contain_text("Sara")
    expect(page.locator("#name")).to_be_hidden()
    expect(page.locator("#name")).to_have_value("Sara")  # for password managers
    shoot(page, "reset")
    fill(page, "SaraSara12")
    expect(page.get_by_role("alert")).to_contain_text("too easy to guess")
    fill(page, "another password")
    expect(page.locator("#who")).to_have_text("Sara")
    accounts.log_in("Sara", "another password")


def test_a_link_in_a_browser_that_is_logged_in(page, server, accounts, sara):
    fill(page, name="Sara")
    expect(page.locator("#who")).to_be_visible()
    page.goto(f"{server.address}/login#invite={accounts.invite().token}")
    expect(page.locator("#intro")).to_contain_text("You are logged in as “\u2068Sara\u2069” now.")
    page.locator("#to-login").click()
    expect(page.locator("#who")).to_have_text("Sara")
    assert len(accounts.open_links()) == 1


def test_show_the_password(page):
    page.locator("#password").fill("secret")
    show = page.get_by_role("button", name="Show the password")
    show.click()
    expect(page.locator("#password")).to_have_attribute("type", "text")
    page.get_by_role("button", name="Hide the password").click()
    expect(page.locator("#password")).to_have_attribute("type", "password")


def test_a_link_from_another_website_finds_the_login(page, server, accounts, sara):
    """The cookie is held back when another site leads here; the login page then lets the person through."""
    fill(page, name="Sara")
    expect(page.locator("#who")).to_be_visible()
    page.route("http://chat.example/", lambda route: route.fulfill(
        content_type="text/html", body=f"<a href='{server.address}/'>Murmurink</a>"))
    page.goto("http://chat.example/")
    seen = []
    page.on("framenavigated", lambda frame: seen.append(frame.url))
    page.get_by_role("link").click()
    expect(page.locator("#who")).to_have_text("Sara")
    assert f"{server.address}/login" in seen


def test_the_server_is_away(page, server, sara):
    server.stop()
    fill(page, name="Sara")
    expect(page.get_by_role("alert")).to_contain_text("Murmurink does not answer.")
    server.start()
    page.errors.clear()  # Firefox reports the failed request itself
    page.locator("#send").click()
    expect(page.locator("#who")).to_have_text("Sara")
