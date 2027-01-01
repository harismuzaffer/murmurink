"""The account menu, the owner's list, and what the browser keeps for whom."""
import re
from pathlib import Path

import pytest
from playwright.sync_api import expect

from browser_tools import CHOSEN, OWN, open_more, wait_for_words, wait_until_still
from murmurink.accounts import Accounts
from test_page import add_handwriting, shoot, speak

PASSWORD = "three green lamps"
TEXT = "نص سارة"


@pytest.fixture
def server(tmp_path, request):
    """The app with the stand-ins, and with accounts."""
    # `import conftest` could bring that of another folder, depending on which tests run.
    tools = request.config.pluginmanager.get_plugin(str(Path(__file__).with_name("conftest.py")))
    (tmp_path / "data").mkdir()
    server = tools.Server(tmp_path / "data", tools.STAND_INS, {}, "--accounts")
    yield server
    server.stop()


@pytest.fixture
def accounts(server):
    """The same accounts, as the command line sees them while the server runs."""
    accounts = Accounts(server.data)
    accounts.join(accounts.invite(owner=True).token, "Sara", PASSWORD)
    accounts.join(accounts.invite().token, "عمر", PASSWORD)
    yield accounts
    accounts.close()


def log_in(page, name="Sara", password=PASSWORD):
    expect(page.locator("#entry")).to_be_visible()
    page.locator("#name").fill(name)
    page.locator("#password").fill(password)
    page.keyboard.press("Enter")
    expect(page.locator("#speak")).to_be_visible()
    expect(page.locator("#open-account:not([hidden])")).to_have_count(1)  # the page's own script has run


@pytest.fixture
def sara(page, accounts):
    """The owner is logged in."""
    log_in(page)
    return page


def choose(page, name):
    """Press something in the account menu."""
    open_more(page)
    page.locator("#open-account").click()
    page.locator("#account-menu").get_by_role("button", name=name, exact=True).click()


def write(page, text):
    page.locator("#writing").click()
    page.keyboard.type(text)
    page.wait_for_timeout(700)  # it is stored every half second


def stored(page):
    """The names and contents of what the browser keeps, without the switches that the tests put on every page."""
    kept = page.evaluate("({ ...localStorage, ...sessionStorage })")
    return {name: content for name, content in kept.items() if (name, content) != ("khatt-speech", CHOSEN)}


def written(page):
    return page.evaluate("[...document.querySelectorAll('#writing .word')].map((word) => word.dataset.text).join(' ')")


def ignore(page, *expected):
    """Firefox reports every refused request itself."""
    page.errors = [error for error in page.errors if not any(one in error for one in expected)]


def test_the_menu_says_who_is_logged_in(sara):
    sara.locator("#open-account").click()
    expect(sara.locator("#account-menu")).to_contain_text("Logged in as")
    expect(sara.locator("#account-name")).to_have_text("Sara")
    expect(sara.locator("#open-people")).to_be_visible()
    shoot(sara, "account_menu")
    sara.keyboard.press("Escape")
    expect(sara.locator("#account-menu")).to_be_hidden()


def test_the_menu_of_a_member_in_arabic_on_a_phone(page, accounts):
    page.set_viewport_size({"width": 375, "height": 720})
    page.locator("#language").click()
    log_in(page, "عمر")
    open_more(page)
    page.locator("#open-account").click()
    wait_until_still(page)
    expect(page.locator("#account-name")).to_have_text("عمر")
    expect(page.locator("#open-people")).to_be_hidden()
    expect(page.locator("#is-owner")).to_be_hidden()
    shoot(page, "account_menu_phone_arabic")
    heights = page.evaluate("[...document.querySelectorAll('#account-menu button:not([hidden])')].map((one) => one.offsetHeight)")
    assert len(heights) == 4 and min(heights) >= 44
    page.get_by_role("button", name="تسجيل الخروج").click()
    expect(page.locator("#leave-dialog")).to_be_visible()
    expect(page.locator("#more")).to_be_hidden()
    shoot(page, "log_out_phone_arabic")
    page.locator("#leave").click()
    expect(page.locator("#entry")).to_be_visible()


def test_text_and_choices_belong_to_the_account_and_go_with_the_logout(sara, accounts):
    add_handwriting(sara)
    write(sara, TEXT)
    kept = stored(sara)
    assert TEXT in kept.values()
    assert all(re.search(r"@[0-9a-f]{16}$", name) for name in kept if name != "khatt-language")
    sara.reload()
    expect(sara.locator("#writing .word")).to_have_count(2)
    choose(sara, "Log out")
    expect(sara.locator("#stay")).to_be_focused()
    sara.locator("#leave").click()
    expect(sara.locator("#entry")).to_be_visible()
    assert set(stored(sara)) <= {"khatt-language"}
    log_in(sara, "عمر")
    assert written(sara) == ""
    expect(sara.locator(OWN)).to_have_count(0)


def test_a_login_that_ends_by_itself_costs_no_text(sara, accounts):
    write(sara, TEXT)
    accounts.log_out_everywhere(accounts.find_name("Sara").id)
    choose(sara, "People")  # any request
    expect(sara.locator("#entry")).to_be_visible()
    ignore(sara, "401")
    log_in(sara)
    expect(sara.locator("#writing .word")).to_have_count(2)
    assert written(sara) == TEXT


def test_speaking_after_the_login_has_ended_leads_to_the_login(sara, accounts):
    write(sara, TEXT)
    accounts.log_out_everywhere(accounts.find_name("Sara").id)
    sara.get_by_role("button", name="Start speaking").click()
    expect(sara.locator("#entry")).to_be_visible()
    ignore(sara, "/ws/dictate")
    log_in(sara)
    expect(sara.locator("#writing .word")).to_have_count(2)
    assert written(sara) == TEXT


def test_another_tab_leaves_when_somebody_logs_out(sara, accounts):
    write(sara, TEXT)
    other = sara.context.new_page()
    other.goto(sara.url)
    write(other, "نص آخر")
    choose(sara, "Log out")
    sara.locator("#leave").click()
    expect(sara.locator("#entry")).to_be_visible()
    expect(other.locator("#entry")).to_be_visible()
    assert set(stored(sara)) | set(stored(other)) <= {"khatt-language"}


def test_a_tab_that_was_left_open_never_works_for_the_next_person(sara, server, accounts):
    """Somebody else logs in in another tab of the same browser, without a logout before."""
    write(sara, TEXT)
    link = accounts.invite()
    other = sara.context.new_page()
    other.goto(f"{server.address}/login#invite={link.token}")
    other.locator("#name").fill("Lina")
    other.locator("#password").fill(PASSWORD)
    other.keyboard.press("Enter")
    expect(other.locator("#speak")).to_be_visible()
    assert written(other) == ""
    sara.get_by_role("button", name="Start speaking").click()  # refused, and then the page becomes Lina's
    expect(sara.locator("#account-name")).to_have_text("Lina")
    ignore(sara, "/ws/dictate")
    assert written(sara) == ""
    assert TEXT in stored(sara).values()  # Sara did not log out, so the text waits for the next login


def test_change_the_password(sara, accounts):
    phone = accounts.log_in("Sara", PASSWORD)
    choose(sara, "Change password")
    problem = sara.locator("#password-dialog .problem")
    sara.get_by_label("Your password now").fill("wrong password")
    sara.get_by_label("New password").fill("short")
    sara.keyboard.press("Enter")
    expect(problem).to_have_text("Use at least 10 characters for the password.")
    sara.get_by_label("New password").fill("another password")
    sara.keyboard.press("Enter")
    expect(problem).to_have_text("This password is not right.")
    ignore(sara, "403")
    shoot(sara, "change_password")
    sara.get_by_label("Your password now").fill(PASSWORD)
    sara.keyboard.press("Enter")
    expect(sara.locator("#password-dialog")).to_be_hidden()
    expect(sara.locator("#message")).to_contain_text("Your password is changed.")
    assert accounts.find_session(phone.token) is None
    assert accounts.log_in("Sara", "another password")
    speak(sara, 4)  # still logged in here


def test_invite_somebody(sara, accounts):
    sara.context.grant_permissions([])
    choose(sara, "People")
    expect(sara.locator("#people li")).to_have_count(2)
    expect(sara.locator("#people li").first).to_contain_text("you, owner, since")
    sara.get_by_label("Who is it for?").fill("Lina")
    sara.keyboard.press("Enter")
    link = sara.get_by_label("Link for “\u2068Lina\u2069”")
    address = link.input_value()
    assert re.fullmatch(r"http://127\.0\.0\.1:\d+/login#invite=[\w-]{43}", address)
    expect(sara.locator("#open-links li")).to_contain_text(["Lina"])
    shoot(sara, "people")
    sara.locator("#people-dialog .close").click()
    choose(sara, "People")
    expect(sara.locator("#open-links li")).to_have_count(1)
    assert address.split("=")[1] not in sara.content(), "a link is shown once"
    entry = accounts.join(address.split("=")[1], "Lina", PASSWORD)
    assert entry.session.account.role == "member"


def test_withdraw_a_link(sara, accounts):
    link = accounts.invite(note="Lina")
    choose(sara, "People")
    sara.get_by_role("button", name="Withdraw: Lina").click()
    expect(sara.locator("#open-links li")).to_have_count(0)
    assert accounts.open_links() == [] and link


def test_block_reset_and_remove(sara, accounts, server):
    choose(sara, "People")
    row = sara.locator("#people li", has_text="عمر")
    row.get_by_role("button", name="Block").click()
    expect(row.get_by_label("Your password")).to_be_focused()
    sara.keyboard.type("wrong password")
    sara.keyboard.press("Enter")
    expect(sara.locator("#people-dialog .problem")).to_have_text("This password is not right.")
    ignore(sara, "403")
    row.get_by_label("Your password").fill(PASSWORD)
    shoot(sara, "people_block")
    sara.keyboard.press("Enter")
    expect(row).to_contain_text("blocked")
    expect(row.get_by_role("button", name="New password link")).to_have_count(0)
    row.get_by_role("button", name="Unblock").click()
    expect(row.get_by_role("button", name="Block: عمر", exact=True)).to_be_visible()

    row.get_by_role("button", name="New password link").click()
    sara.keyboard.type(PASSWORD)
    sara.keyboard.press("Enter")
    address = sara.get_by_label("Link for “\u2068عمر\u2069”").input_value()
    assert accounts.read_link(address.split("#reset=")[1]).name == "عمر"

    folder = accounts.folder(accounts.find_name("عمر").id)
    row.get_by_role("button", name="Remove").click()
    row.get_by_role("button", name="Cancel").click()
    expect(row.get_by_role("button", name="Remove")).to_be_visible()
    row.get_by_role("button", name="Remove").click()
    sara.keyboard.type(PASSWORD)
    sara.keyboard.press("Enter")
    expect(sara.locator("#people li")).to_have_count(1)
    assert not folder.exists()


def test_the_list_on_a_phone_in_arabic(page, accounts):
    accounts.invite(note="لينا")
    page.set_viewport_size({"width": 375, "height": 720})
    page.locator("#language").click()
    log_in(page)
    choose(page, "الأشخاص")
    expect(page.locator("#people li")).to_have_count(2)
    page.get_by_role("button", name="إنشاء رابط").click()
    expect(page.locator("#new-link input")).to_be_visible()
    shoot(page, "people_phone_arabic")
    dialog = "document.querySelector('#people-dialog')"
    assert page.evaluate(f"{dialog}.scrollWidth <= {dialog}.clientWidth")
    page.locator("#people li").nth(1).scroll_into_view_if_needed()
    shoot(page, "people_phone_arabic_2")


def test_delete_my_account(page, accounts):
    log_in(page, "عمر")
    folder = accounts.folder(accounts.find_name("عمر").id)
    write(page, TEXT)
    choose(page, "Delete my account")
    expect(page.locator("#delete-password")).to_be_focused()
    shoot(page, "delete_account")
    page.keyboard.type(PASSWORD)
    page.keyboard.press("Enter")
    expect(page.locator("#entry")).to_be_visible()
    assert not folder.exists()
    assert [one.name for one in accounts.all()] == ["Sara"]
    assert set(stored(page)) <= {"khatt-language"}


def test_the_last_owner_cannot_leave(sara):
    choose(sara, "Delete my account")
    sara.keyboard.type(PASSWORD)
    sara.keyboard.press("Enter")
    expect(sara.locator("#leave-dialog .problem")).to_contain_text("only owner's account")
    ignore(sara, "409")


def test_blocked_while_speaking(page, accounts):
    log_in(page, "عمر")
    page.get_by_role("button", name="Start speaking").click()
    wait_for_words(page, 3)
    accounts.log_out_everywhere(accounts.find_name("عمر").id)
    # The command line cannot tell the server; the owner's page does. Here the next request notices.
    page.get_by_role("button", name="Stop").click()
    expect(page.get_by_role("button", name="Start speaking")).to_be_visible()
    page.get_by_role("button", name="Start speaking").click()
    expect(page.locator("#entry")).to_be_visible()
    ignore(page, "/ws/dictate")


def test_the_owner_finds_the_text_from_before_the_accounts(page, server, accounts):
    page.evaluate("""() => {
      localStorage.setItem("khatt-text-1-old", "نص قديم");
      localStorage.setItem("khatt-page", '{"background":"cream"}');
    }""")
    log_in(page)
    expect(page.locator("#writing .word")).to_have_count(2)
    assert written(page) == "نص قديم"
    expect(page.locator("#sheet")).to_have_attribute("data-background", "cream")
    assert not [name for name in stored(page) if "@" not in name and name != "khatt-language"]


def test_a_member_does_not_get_the_text_from_before(page, accounts):
    page.evaluate("localStorage.setItem('khatt-text-1-old', 'نص قديم')")
    log_in(page, "عمر")
    assert written(page) == ""
