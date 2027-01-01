"""The storage: accounts, sessions, links, and what happens when things go wrong at a bad moment."""
import os
import shutil
import sqlite3
import stat

import pytest

from murmurink.accounts import Accounts, BadDatabase, passwords, store
from murmurink.accounts.store import DAY

from account_tools import PASSWORD, at_once, code_of


def everything_on_disk(folder) -> bytes:
    return b"".join(file.read_bytes() for file in folder.glob("accounts.db*"))


# Invitations and logging in

def test_from_invitation_to_logout(accounts):
    link = accounts.invite(owner=True)
    assert accounts.read_link(link.token)._replace(token=link.token) == link
    entry = accounts.join(link.token, " Sara ", PASSWORD)
    assert (entry.session.account.name, entry.session.account.role) == ("Sara", "owner")
    assert accounts.find_session(entry.token) == entry.session
    assert accounts.folder(entry.session.account.id).is_dir()
    again = accounts.log_in("sara", PASSWORD)
    assert again.token != entry.token
    accounts.log_out(entry.session.id)
    assert accounts.find_session(entry.token) is None
    assert accounts.find_session(again.token)


def test_only_hashes_are_stored(accounts, folder, join):
    link, entry = accounts.invite(), join("Sara")
    content = everything_on_disk(folder)
    for secret in (link.token, entry.token, entry.device, PASSWORD):
        assert secret.encode() not in content
        assert len(secret) >= 17
    assert link.token not in repr(accounts.open_links())


@pytest.mark.parametrize("token", ["", "x", "\ud800", "0" * 100_000, "' OR 1=1 --"])
def test_invented_tokens(accounts, join, token):
    join("Sara")
    accounts.invite()
    assert accounts.find_session(token) is None
    assert code_of(accounts.read_link, token) == "bad_link"
    assert code_of(accounts.join, token, "Omar", PASSWORD) == "bad_link"
    assert code_of(accounts.reset, token, PASSWORD) == "bad_link"


def test_wrong_name_and_wrong_password_give_the_same_answer(accounts, join):
    join("Sara")
    assert code_of(accounts.log_in, "Sara", "not the password") == "wrong_login"
    assert code_of(accounts.log_in, "Nobody", PASSWORD) == "wrong_login"
    assert code_of(accounts.log_in, "", "") == "wrong_login"
    assert code_of(accounts.log_in, "x" * 100_000, PASSWORD) == "wrong_login"


def test_an_unknown_name_costs_one_hash_too(accounts, join, monkeypatch):
    join("Sara")
    hashes = []
    real = passwords.scrypt
    monkeypatch.setattr(passwords, "scrypt", lambda *given: hashes.append(given[2:]) or real(*given))
    code_of(accounts.log_in, "Sara", "not the password")
    code_of(accounts.log_in, "Nobody", "not the password")
    assert len(hashes) == 2 and hashes[0] == hashes[1]


def test_sessions_end_after_30_days(accounts, clock, join):
    entry = join("Sara")
    clock.now += 30 * DAY - 1
    assert accounts.find_session(entry.token)
    clock.now += 1
    assert accounts.find_session(entry.token) is None
    assert accounts.sessions(entry.session.account.id) == []


# Links

def test_a_link_works_once(accounts):
    link = accounts.invite()
    accounts.join(link.token, "Sara", PASSWORD)
    assert code_of(accounts.join, link.token, "Omar", PASSWORD) == "bad_link"
    assert accounts.open_links() == []


def test_a_link_used_twice_at_the_same_moment(accounts):
    for number in range(10):
        link = accounts.invite()
        names = [f"{letter}ara {number}x" for letter in "bcdf"]
        results = at_once(*(lambda name=name: accounts.join(link.token, name, PASSWORD) for name in names))
        assert results.count("bad_link") == 3
    assert len(accounts.all()) == 10


def test_a_link_used_by_two_programs_at_the_same_moment(accounts, folder, clock):
    other = Accounts(folder, clock)
    try:
        for number in range(10):
            link = accounts.invite()
            results = at_once(lambda: accounts.join(link.token, f"Sara {number}x", PASSWORD),
                              lambda: other.join(link.token, f"Omar {number}x", PASSWORD))
            assert results.count("bad_link") == 1
    finally:
        other.close()
    assert len(accounts.all()) == 10


def test_expired_and_withdrawn_links(accounts, clock, join):
    account = join("Sara").session.account.id
    late, withdrawn, reset = accounts.invite(), accounts.invite(), accounts.reset_link(account)
    accounts.withdraw(withdrawn.id)
    assert code_of(accounts.join, withdrawn.token, "Omar", PASSWORD) == "bad_link"
    assert code_of(accounts.withdraw, withdrawn.id) == "no_link"
    clock.now += DAY
    assert code_of(accounts.reset, reset.token, "another password") == "bad_link"
    clock.now += 6 * DAY - 1
    assert accounts.read_link(late.token)
    clock.now += 1
    assert code_of(accounts.join, late.token, "Omar", PASSWORD) == "bad_link"
    assert accounts.open_links() == []


def test_a_link_that_ends_while_the_password_is_hashed(accounts, monkeypatch):
    link = accounts.invite()
    real = passwords.make_hash
    monkeypatch.setattr(passwords, "make_hash", lambda password: accounts.withdraw(link.id) or real(password))
    assert code_of(accounts.join, link.token, "Sara", PASSWORD) == "bad_link"
    assert accounts.all() == []


def test_a_link_only_does_what_it_is_for(accounts, join):
    account = join("Sara").session.account.id
    assert code_of(accounts.reset, accounts.invite().token, PASSWORD) == "bad_link"
    assert code_of(accounts.join, accounts.reset_link(account).token, "Omar", PASSWORD) == "bad_link"


def test_a_mistake_does_not_use_up_the_link(accounts, join):
    join("Sara")
    link = accounts.invite()
    assert code_of(accounts.join, link.token, "SARA", PASSWORD) == "name_taken"
    assert code_of(accounts.join, link.token, "Omar", "short") == "short_password"
    assert code_of(accounts.join, link.token, "\u202eOmar", PASSWORD) == "bad_name"
    accounts.join(link.token, "Omar", PASSWORD)


def test_two_people_take_the_same_name_at_the_same_moment(accounts):
    links = [accounts.invite(), accounts.invite()]
    results = at_once(lambda: accounts.join(links[0].token, "Zoé", PASSWORD),
                      lambda: accounts.join(links[1].token, "ZOE\u0301", PASSWORD))
    assert results.count("name_taken") == 1
    assert len(accounts.all()) == 1 and len(accounts.open_links()) == 1


def test_a_new_owner_link_replaces_the_last_one(accounts):
    first, second = accounts.invite(owner=True), accounts.invite(owner=True)
    assert code_of(accounts.read_link, first.token) == "bad_link"
    assert accounts.read_link(second.token)


def test_open_links_have_a_limit_and_a_tidy_note(accounts):
    accounts.invite(note="for my sister")
    assert accounts.open_links()[0].note == "for my sister"
    assert code_of(accounts.invite, note="x" * 41) == "bad_note"
    assert code_of(accounts.invite, note="\u202ex") == "bad_note"
    for _ in range(store.MAX_OPEN_LINKS - 1):
        accounts.invite()
    assert code_of(accounts.invite) == "too_many_links"


# New passwords

def test_reset_ends_all_sessions(accounts, join):
    entry = join("Sara")
    link = accounts.reset_link(entry.session.account.id)
    assert accounts.find_session(entry.token), "making a link changes nothing yet"
    fresh = accounts.reset(link.token, "another password")
    assert accounts.find_session(entry.token) is None
    assert accounts.find_session(fresh.token)
    assert not accounts.knows_device("Sara", entry.device)
    assert code_of(accounts.log_in, "Sara", PASSWORD) == "wrong_login"
    assert code_of(accounts.reset, link.token, "a third password") == "bad_link"


def test_change_password(accounts, join):
    entry = join("Sara")
    other = accounts.log_in("Sara", PASSWORD)
    link = accounts.reset_link(entry.session.account.id)
    assert code_of(accounts.change_password, entry.session, "wrong password", "another password") == "wrong_password"
    assert accounts.find_session(other.token)
    device = accounts.change_password(entry.session, PASSWORD, "another password")
    assert accounts.find_session(entry.token)
    assert accounts.find_session(other.token) is None
    assert code_of(accounts.read_link, link.token) == "bad_link"
    assert accounts.knows_device("Sara", device) and not accounts.knows_device("Sara", other.device)


def test_the_password_changes_while_somebody_logs_in_with_the_old_one(accounts, join, monkeypatch):
    session = join("Sara").session
    real = passwords.is_right

    def slow(password, stored):
        monkeypatch.setattr(passwords, "is_right", real)
        right = real(password, stored)
        accounts.change_password(session, PASSWORD, "another password")
        return right

    monkeypatch.setattr(passwords, "is_right", slow)
    assert code_of(accounts.log_in, "Sara", PASSWORD) == "wrong_login"


def test_known_devices(accounts, clock, join):
    sara, omar = join("Sara"), join("Omar")
    assert accounts.knows_device("SARA", sara.device)
    assert not accounts.knows_device("Omar", sara.device)
    assert not accounts.knows_device("Sara", "")
    for _ in range(store.MAX_DEVICES):
        accounts.log_in("Sara", PASSWORD)
    assert not accounts.knows_device("Sara", sara.device)
    clock.now += 365 * DAY
    assert not accounts.knows_device("Omar", omar.device)


# Blocking and deleting

def test_blocking(accounts, join):
    join("Owner", owner=True)
    entry = join("Sara")
    account = entry.session.account.id
    link = accounts.reset_link(account)
    accounts.block(account)
    assert accounts.find_session(entry.token) is None
    assert code_of(accounts.log_in, "Sara", PASSWORD) == "blocked"
    assert code_of(accounts.log_in, "Sara", "not the password") == "wrong_login"
    assert code_of(accounts.reset, link.token, "another password") == "bad_link"
    assert code_of(accounts.reset_link, account) == "blocked"
    accounts.unblock(account)
    assert accounts.find_session(entry.token) is None, "the old session must not come back"
    assert accounts.log_in("Sara", PASSWORD)


def test_blocking_withdraws_the_invitations_that_an_owner_made(accounts, join):
    join("Owner", owner=True)
    second = join("Second", owner=True).session.account.id
    link = accounts.invite(made_by=second)
    accounts.block(second)
    assert code_of(accounts.read_link, link.token) == "bad_link"


def test_blocked_while_logging_in(accounts, join, monkeypatch):
    account = join("Sara").session.account.id
    real = passwords.is_right
    monkeypatch.setattr(passwords, "is_right", lambda *given: accounts.block(account) or real(*given))
    assert code_of(accounts.log_in, "Sara", PASSWORD) == "wrong_login"
    assert accounts.sessions(account) == []


def test_the_last_owner_stays(accounts, join):
    owner = join("Owner", owner=True).session.account.id
    join("Sara")
    assert code_of(accounts.block, owner) == "last_owner"
    assert code_of(accounts.close_account, owner) == "last_owner"
    second = join("Second", owner=True).session.account.id
    accounts.block(owner)
    assert code_of(accounts.close_account, second) == "last_owner", "a blocked owner does not count"
    accounts.close_account(owner)


def test_two_owners_leave_at_the_same_moment(accounts, join):
    for number in range(10):
        owners = [one.id for one in accounts.all()]
        while len(owners) < 2:
            owners.append(join(f"Owner {number}{len(owners)}x", owner=True).session.account.id)
        results = at_once(*(lambda one=one: accounts.close_account(one) for one in owners))
        assert results.count("last_owner") == 1


def test_deleting_leaves_nothing(accounts, folder, join):
    join("Owner", owner=True)
    entry = join("Unmistakable")
    account = entry.session.account.id
    (accounts.folder(account) / "handwritings").mkdir()
    (accounts.folder(account) / "words.json").write_text("{}")
    accounts.close_account(account)
    assert accounts.find_session(entry.token) is None
    assert not accounts.knows_device("Unmistakable", entry.device)
    assert code_of(accounts.log_in, "Unmistakable", PASSWORD) == "wrong_login"
    assert code_of(accounts.folder, account) == "no_account"
    accounts.remove_files(account)
    assert not (folder / "accounts" / account).exists()
    assert code_of(accounts.close_account, account) == "no_account"
    assert b"nmistakable" not in everything_on_disk(folder)
    assert account.encode() not in everything_on_disk(folder)
    assert [one.name for one in accounts.all()] == ["Owner"]


def test_a_crash_between_the_list_and_the_folder(accounts, folder, clock, join):
    account = join("Sara").session.account.id
    (accounts.folder(account) / "words.json").write_text("{}")
    accounts.close_account(account)
    accounts.close()  # the crash
    after = Accounts(folder, clock)
    assert after.all() == []
    assert code_of(after.log_in, "Sara", PASSWORD) == "wrong_login"
    after.finish_removals()
    assert not (folder / "accounts" / account).exists()
    assert after.read("SELECT * FROM accounts") == []
    after.join(after.invite().token, "Sara", PASSWORD)  # the name is free
    after.close()


def test_files_that_cannot_be_deleted_now_are_deleted_later(accounts, join, monkeypatch):
    account = join("Sara").session.account.id
    accounts.close_account(account)
    with monkeypatch.context() as broken:
        def refuse(folder):
            raise PermissionError("no")
        broken.setattr(shutil, "rmtree", refuse)
        assert code_of(accounts.remove_files, account) == "files_left"
        accounts.finish_removals()  # still impossible, and no reason not to start
    accounts.finish_removals()
    assert not (accounts.folders / account).exists()


def test_only_closed_accounts_lose_their_files(accounts, join):
    account = join("Sara").session.account.id
    assert code_of(accounts.remove_files, account) == "no_account"
    for name in ("..", "", "/"):
        assert code_of(accounts.remove_files, name) == "no_account"
        assert code_of(accounts.folder, name) == "no_account"
    assert accounts.folder(account).is_dir()


# The file

def test_permissions(tmp_path, clock):
    old = os.umask(0)  # the most careless setting
    try:
        data = tmp_path / "open"
        data.mkdir()
        accounts = Accounts(data, clock)
        entry = accounts.join(accounts.invite().token, "Sara", PASSWORD)
    finally:
        os.umask(old)
    files = list(data.glob("accounts.db*"))
    assert len(files) == 3  # with -wal and -shm
    assert {stat.S_IMODE(file.stat().st_mode) for file in files} == {0o600}
    folders = [data / "accounts", accounts.folder(entry.session.account.id)]
    assert {stat.S_IMODE(folder.stat().st_mode) for folder in folders} == {0o700}
    accounts.close()


def test_accounts_survive_a_restart(accounts, folder, clock, join):
    entry = join("Sara")
    accounts.close()
    after = Accounts(folder, clock)
    assert after.find_session(entry.token) == entry.session
    after.close()


@pytest.mark.parametrize("damage", ["garbage", "middle", "other", "newer"])
def test_a_file_that_cannot_be_used_is_left_alone(accounts, folder, clock, join, damage):
    for number in range(30):
        join(f"Sara {number}x")
    accounts.close()
    file = folder / "accounts.db"
    if damage == "garbage":
        file.write_bytes(b"not a database at all" * 100)
    elif damage == "middle":
        content = bytearray(file.read_bytes())
        content[4096:12288] = b"\xff" * 8192
        file.write_bytes(content)
    else:
        db = sqlite3.connect(file)
        db.execute(f"PRAGMA user_version = {0 if damage == 'other' else 99}")
        db.commit()
        db.close()
    before = file.read_bytes()
    with pytest.raises(BadDatabase):
        Accounts(folder, clock)
    assert file.read_bytes() == before


def test_two_programs_make_the_file_at_the_same_moment(folder, clock):
    made = at_once(*[lambda: Accounts(folder, clock)] * 4)
    assert all(isinstance(one, Accounts) for one in made)
    link = made[0].invite()
    assert made[3].read_link(link.token).id == link.id
    [one.close() for one in made]


def test_many_threads(accounts, join):
    """Reading, writing and hashing at once: no lost change, no "database is locked"."""
    tokens = [join(f"Sara {number}x").token for number in range(4)]

    def work(number):
        for _ in range(20):
            session = accounts.find_session(tokens[number])
            entry = accounts.log_in(f"Sara {number}x", PASSWORD)
            assert accounts.find_session(entry.token).account == session.account
            accounts.log_out(entry.session.id)
        return "done"

    assert at_once(*(lambda number=number: work(number) for number in range(4))) == ["done"] * 4
    assert all(len(accounts.sessions(one.id)) == 1 for one in accounts.all())


def test_a_failed_change_leaves_nothing_behind(accounts, join, monkeypatch):
    link = accounts.invite()

    def full(*given):
        raise sqlite3.OperationalError("database or disk is full")

    with monkeypatch.context() as broken:
        broken.setattr(Accounts, "open_session", full)
        with pytest.raises(sqlite3.OperationalError):
            accounts.join(link.token, "Sara", PASSWORD)
    assert accounts.all() == []
    accounts.join(link.token, "Sara", PASSWORD)
