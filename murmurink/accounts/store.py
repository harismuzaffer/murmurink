"""The accounts, their sessions and links in data/accounts.db, and their folders in data/accounts/<id>/.

Tokens (sessions, links, known devices) are 256 random bits. Only their SHA-256 is stored, so a stolen copy
of the file opens nothing. Every change is one short transaction, and its conditions are checked inside it:
passwords are hashed before it begins.
"""
import fcntl
import hashlib
import logging
import os
import secrets
import shutil
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

from murmurink.accounts import passwords
from murmurink.accounts.names import clean_name, name_key
from murmurink.accounts.problems import AccountProblem, BadDatabase

log = logging.getLogger(__name__)

DAY = 24 * 60 * 60
SESSION_DAYS = 30
DEVICE_DAYS = 365
INVITATION_DAYS = 7
RESET_DAYS = 1
MAX_DEVICES = 20  # of one account; the oldest is forgotten
MAX_OPEN_LINKS = 50
MAX_NOTE = 40
PATIENCE = 5  # seconds to wait for another program that is writing
OWNER, MEMBER = "owner", "member"

VERSION = 1
# `leaving`: the account is closed and only its files are still being deleted.
SCHEMA = """
CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE, password TEXT NOT NULL,
    role TEXT NOT NULL, created REAL NOT NULL, blocked INTEGER NOT NULL DEFAULT 0, leaving INTEGER NOT NULL DEFAULT 0);
CREATE TABLE sessions (hash TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, account TEXT NOT NULL REFERENCES accounts(id),
    created REAL NOT NULL, expires REAL NOT NULL);
CREATE TABLE devices (hash TEXT PRIMARY KEY, account TEXT NOT NULL REFERENCES accounts(id), created REAL NOT NULL);
CREATE TABLE links (hash TEXT PRIMARY KEY, id TEXT NOT NULL UNIQUE, kind TEXT NOT NULL, role TEXT NOT NULL,
    account TEXT REFERENCES accounts(id), made_by TEXT REFERENCES accounts(id), note TEXT NOT NULL,
    created REAL NOT NULL, expires REAL NOT NULL);
CREATE INDEX sessions_of ON sessions(account);
CREATE INDEX devices_of ON devices(account);
"""
# A finished change survives a power cut, and what is deleted is overwritten.
SETTINGS = ("synchronous = FULL", "foreign_keys = ON", "secure_delete = ON", "trusted_schema = OFF")
ACTIVE = "NOT blocked AND NOT leaving"


class Account(NamedTuple):
    """An account as its owner and the server's owner may see it."""

    id: str
    name: str
    role: str
    created: float
    blocked: bool

    @property
    def is_owner(self) -> bool:
        return self.role == OWNER


class Session(NamedTuple):
    """A login that is still good. `id` may be shown; it does not open anything."""

    id: str
    account: Account
    created: float
    expires: float


class Entry(NamedTuple):
    """What a browser gets after logging in: both tokens belong in cookies and nowhere else."""

    token: str
    device: str  # proves later that somebody has logged in to this account from here
    session: Session


class Link(NamedTuple):
    """An invitation or a way to a new password. `token` is empty when the link is only listed."""

    id: str
    kind: str  # "invite" or "reset"
    name: str  # of the account that gets a new password
    role: str
    note: str  # the owner's own reminder of whom it is for
    created: float
    expires: float
    token: str = ""

    @property
    def address(self) -> str:
        """Where a new link leads on the site. The secret stands behind #, which browsers never send to a server."""
        return f"/login#{self.kind}={self.token}"


@contextmanager
def only_one(folder: Path) -> Iterator[None]:
    """Let one program at a time open the accounts: two that make a new file at once would find it half made."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)  # also gives the lock back


class Accounts:
    """All accounts of one server. `clock` gives the time in seconds, like time.time."""

    def __init__(self, data: Path, clock: Callable[[], float] = time.time):
        self.file = data / "accounts.db"
        self.folders = data / "accounts"
        self.clock = clock
        make_private_folder(self.folders)
        make_private_file(self.file)
        # Two connections: finding a session never waits for a change that is being written to the disk.
        self.reader, self.reading = connect(self.file), threading.Lock()
        self.writer, self.writing = connect(self.file), threading.Lock()
        try:
            with only_one(self.folders):
                self.prepare()
        except sqlite3.DatabaseError as error:
            self.close()
            raise BadDatabase(f"{self.file} is damaged or in use by something else ({error}). "
                              "Nothing was changed. Put back a copy of it, with its -wal file if there is one.") from error
        except BadDatabase:
            self.close()
            raise

    def prepare(self) -> None:
        """Make the tables in a new file, and refuse one that this program does not understand."""
        for db in (self.reader, self.writer):
            for setting in SETTINGS:
                db.execute(f"PRAGMA {setting}")
        if self.writer.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise sqlite3.DatabaseError("its check failed")
        version = self.writer.execute("PRAGMA user_version").fetchone()[0]
        has_tables = self.writer.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]
        if version > VERSION:
            raise BadDatabase(f"{self.file} was written by a newer Murmurink. Start that version.")
        if version == 0 and has_tables:
            raise BadDatabase(f"{self.file} is not a list of Murmurink accounts.")
        self.writer.execute("PRAGMA journal_mode = WAL")
        with self.change() as db:
            if version == 0:
                for statement in SCHEMA.split(";\n"):
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {VERSION}")
            self.drop_expired(db)

    def close(self) -> None:
        """Close the file. No method may be used after this."""
        self.reader.close()
        self.writer.close()

    @contextmanager
    def change(self) -> Iterator[sqlite3.Connection]:
        """One transaction: all of it happens, or nothing."""
        with self.writing:
            self.writer.execute("BEGIN IMMEDIATE")  # no other program can write between a check and its change
            try:
                yield self.writer
                self.writer.execute("COMMIT")
            except BaseException:
                if self.writer.in_transaction:
                    self.writer.execute("ROLLBACK")
                raise

    def read(self, question: str, *values) -> list[tuple]:
        """The rows that answer a question."""
        with self.reading:
            return self.reader.execute(question, values).fetchall()

    # Logging in and out

    def log_in(self, name: str, password: str) -> Entry:
        """Start a session. A wrong name and a wrong password take the same time and give the same answer."""
        found = self.read("SELECT id, password, blocked FROM accounts WHERE name_key = ? AND NOT leaving", name_key(name))
        account, stored, blocked = found[0] if found else ("", None, False)
        if not passwords.is_right(password, stored):
            raise AccountProblem("wrong_login", 403)
        if blocked:  # said only to somebody who knows the password
            raise AccountProblem("blocked", 403)
        with self.change() as db:
            # The password may have been changed, or the account blocked, while this one was being checked.
            if not db.execute(f"SELECT 1 FROM accounts WHERE id = ? AND password = ? AND {ACTIVE}",
                              (account, stored)).fetchone():
                raise AccountProblem("wrong_login", 403)
            self.drop_expired(db)
            return self.open_session(db, account)

    def open_session(self, db: sqlite3.Connection, account: str) -> Entry:
        """Part of a transaction that has checked that this person may come in."""
        now = self.clock()
        token, session = new_token(), new_id()
        db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?, ?)",
                   (digest(token), session, account, now, now + SESSION_DAYS * DAY))
        device = self.remember_device(db, account)
        return Entry(token, device, Session(session, get_account(db, account), now, now + SESSION_DAYS * DAY))

    def remember_device(self, db: sqlite3.Connection, account: str) -> str:
        """Part of a transaction: a token for a browser that has shown the right password."""
        device = new_token()
        db.execute("INSERT INTO devices VALUES (?, ?, ?)", (digest(device), account, self.clock()))
        db.execute("DELETE FROM devices WHERE account = ? AND hash NOT IN "
                   "(SELECT hash FROM devices WHERE account = ? ORDER BY created DESC, rowid DESC LIMIT ?)",
                   (account, account, MAX_DEVICES))
        return device

    def find_session(self, token: str) -> Session | None:
        """The session with this token, unless it ended, or its account is blocked or gone."""
        rows = self.read(
            "SELECT s.id, s.created, s.expires, a.id, a.name, a.role, a.created, a.blocked FROM sessions s "
            f"JOIN accounts a ON a.id = s.account WHERE s.hash = ? AND s.expires > ? AND {ACTIVE}",
            digest(token), self.clock())
        if not rows:
            return None
        session, created, expires, *account = rows[0]
        return Session(session, make_account(account), created, expires)

    def knows_device(self, name: str, device: str) -> bool:
        """Whether somebody has logged in to the account with this name from this browser before."""
        return bool(self.read("SELECT 1 FROM devices d JOIN accounts a ON a.id = d.account "
                              "WHERE d.hash = ? AND a.name_key = ? AND d.created > ?",
                              digest(device), name_key(name), self.clock() - DEVICE_DAYS * DAY))

    def log_out(self, session: str) -> None:
        """End one session, by its id."""
        with self.change() as db:
            db.execute("DELETE FROM sessions WHERE id = ?", (session,))

    def log_out_everywhere(self, account: str) -> None:
        """End all sessions of an account, and forget the browsers it was used from."""
        with self.change() as db:
            shut_out(db, account)

    def sessions(self, account: str) -> list[dict]:
        """The open sessions of an account, newest first."""
        rows = self.read("SELECT id, created, expires FROM sessions WHERE account = ? AND expires > ? "
                         "ORDER BY created DESC", account, self.clock())
        return [{"id": session, "created": created, "expires": expires} for session, created, expires in rows]

    # Links

    def invite(self, made_by: str | None = None, owner: bool = False, note: str = "") -> Link:
        """A link for one new account. A new link for an owner replaces the one before it."""
        if not isinstance(note, str) or len(note) > MAX_NOTE or not all(c.isprintable() for c in note):
            raise AccountProblem("bad_note")
        with self.change() as db:
            if owner:
                db.execute("DELETE FROM links WHERE kind = 'invite' AND role = ?", (OWNER,))
            return self.make_link(db, "invite", OWNER if owner else MEMBER, INVITATION_DAYS, made_by=made_by, note=note)

    def reset_link(self, account: str, made_by: str | None = None) -> Link:
        """A link to a new password for an account. It replaces an earlier one."""
        with self.change() as db:
            found = get_account(db, account)
            if found.blocked:
                raise AccountProblem("blocked", 409)
            db.execute("DELETE FROM links WHERE account = ?", (account,))
            return self.make_link(db, "reset", found.role, RESET_DAYS, account, found.name, made_by)

    def make_link(self, db: sqlite3.Connection, kind: str, role: str, days: int, account: str | None = None,
                  name: str = "", made_by: str | None = None, note: str = "") -> Link:
        """Part of the transaction of `invite` and `reset_link`."""
        self.drop_expired(db)
        if db.execute("SELECT count(*) FROM links").fetchone()[0] >= MAX_OPEN_LINKS:
            raise AccountProblem("too_many_links", 409)
        link = Link(new_id(), kind, name, role, note, self.clock(), self.clock() + days * DAY, new_token())
        db.execute("INSERT INTO links VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                   (digest(link.token), link.id, kind, role, account, made_by, note, link.created, link.expires))
        return link

    def read_link(self, token: str) -> Link:
        """What an open link is for. Looking does not use it up."""
        found = self.links("l.hash = ?", digest(token))
        if not found:
            raise AccountProblem("bad_link", 410)
        return found[0]

    def open_links(self) -> list[Link]:
        """All links that still work, newest first."""
        return self.links("1")

    def links(self, condition: str, *values) -> list[Link]:
        rows = self.read("SELECT l.id, l.kind, coalesce(a.name, ''), l.role, l.note, l.created, l.expires FROM links l "
                         f"LEFT JOIN accounts a ON a.id = l.account WHERE {condition} AND l.expires > ? "
                         "ORDER BY l.created DESC", *values, self.clock())
        return [Link(*row) for row in rows]

    def withdraw(self, link: str) -> None:
        """Make an open link useless, by its id."""
        with self.change() as db:
            if not db.execute("DELETE FROM links WHERE id = ?", (link,)).rowcount:
                raise AccountProblem("no_link", 404)

    def use_up(self, db: sqlite3.Connection, token: str, kind: str) -> tuple[str, str]:
        """Take a link out of the list, in the transaction that does what it is for. Only one caller gets it."""
        row = db.execute("DELETE FROM links WHERE hash = ? AND kind = ? AND expires > ? RETURNING role, account",
                         (digest(token), kind, self.clock())).fetchone()
        if not row:
            raise AccountProblem("bad_link", 410)
        return row

    def join(self, token: str, name: str, password: str) -> Entry:
        """Make an account with an invitation, and log in to it."""
        if self.read_link(token).kind != "invite":  # first, so that nobody without a link costs us a slow hash
            raise AccountProblem("bad_link", 410)
        name = clean_name(name)
        passwords.check_new(password, name)
        key = name_key(name)
        if self.read("SELECT 1 FROM accounts WHERE name_key = ?", key):
            raise AccountProblem("name_taken", 409)
        stored = passwords.make_hash(password)
        account = new_id()
        with self.change() as db:
            role, _ = self.use_up(db, token, "invite")
            try:
                db.execute("INSERT INTO accounts (id, name, name_key, password, role, created) VALUES (?, ?, ?, ?, ?, ?)",
                           (account, name, key, stored, role, self.clock()))
            except sqlite3.IntegrityError as error:  # somebody else took the name just now; the link stays open
                raise AccountProblem("name_taken", 409) from error
            entry = self.open_session(db, account)
        try:
            self.folder(account)
        except OSError:
            log.exception("No folder yet for the account %s; it is made when it is needed", account)
        return entry

    def reset(self, token: str, password: str) -> Entry:
        """Set a new password with a link, end all sessions, and log in."""
        link = self.read_link(token)
        if link.kind != "reset":
            raise AccountProblem("bad_link", 410)
        passwords.check_new(password, link.name)
        stored = passwords.make_hash(password)
        with self.change() as db:
            _, account = self.use_up(db, token, "reset")
            db.execute("UPDATE accounts SET password = ? WHERE id = ?", (stored, account))
            shut_out(db, account)
            return self.open_session(db, account)

    # One's own account

    def check_password(self, account: str, password: str) -> str:
        """Refuse a wrong password; for steps that a stolen session must not be enough for. Returns its hash."""
        found = self.read("SELECT password FROM accounts WHERE id = ?", account)
        stored = found[0][0] if found else None
        if not passwords.is_right(password, stored):
            raise AccountProblem("wrong_password", 403)
        return stored

    def change_password(self, session: Session, old: str, new: str) -> str:
        """Change the password, end all other sessions and forget all browsers. Returns a new `device` for this one."""
        account = session.account
        passwords.check_new(new, account.name)
        checked = self.check_password(account.id, old)
        stored = passwords.make_hash(new)
        with self.change() as db:
            if not db.execute(f"UPDATE accounts SET password = ? WHERE id = ? AND password = ? AND {ACTIVE}",
                              (stored, account.id, checked)).rowcount:
                raise AccountProblem("wrong_password", 403)
            shut_out(db, account.id, keep=session.id)
            db.execute("DELETE FROM links WHERE account = ?", (account.id,))
            return self.remember_device(db, account.id)

    # All accounts

    def all(self) -> list[Account]:
        """Every account, oldest first."""
        return [make_account(row) for row in self.read(
            "SELECT id, name, role, created, blocked FROM accounts WHERE NOT leaving ORDER BY created, rowid")]

    def get(self, account: str) -> Account:
        """One account by its id."""
        found = [one for one in self.all() if one.id == account]
        if not found:
            raise AccountProblem("no_account", 404)
        return found[0]

    def find_name(self, name: str) -> Account:
        """One account by its name."""
        found = [one for one in self.all() if name_key(one.name) == name_key(name)]
        if not found:
            raise AccountProblem("no_account", 404)
        return found[0]

    def block(self, account: str) -> None:
        """Keep somebody out, without deleting anything."""
        with self.change() as db:
            keep_an_owner(db, get_account(db, account))
            db.execute("UPDATE accounts SET blocked = 1 WHERE id = ?", (account,))
            shut_out(db, account)
            drop_links(db, account)

    def unblock(self, account: str) -> None:
        """Let somebody in again, with the old password."""
        with self.change() as db:
            get_account(db, account)
            db.execute("UPDATE accounts SET blocked = 0 WHERE id = ?", (account,))

    def close_account(self, account: str) -> None:
        """The first half of deleting: nobody can use the account from now on, and its name is free again.

        `remove_files` is the second half. Between them the server stops what still works for this account.
        """
        with self.change() as db:
            keep_an_owner(db, get_account(db, account))
            shut_out(db, account)
            drop_links(db, account)
            # The row stays until the files are gone, so that a start after a crash knows what to delete.
            # No name contains a slash, so this one cannot be in anybody's way.
            db.execute("UPDATE accounts SET leaving = 1, name = '', name_key = ?, password = '' WHERE id = ?",
                       (f"/{account}", account))

    def remove_files(self, account: str) -> None:
        """Delete the folder of a closed account, then the last trace of it in the list."""
        if not self.read("SELECT 1 FROM accounts WHERE id = ? AND leaving", account):
            raise AccountProblem("no_account", 404)
        try:
            folder = self.folders / account
            if folder.exists():
                shutil.rmtree(folder)
            flush(self.folders)
        except OSError as error:
            log.exception("The files of the closed account %s could not be deleted", account)
            raise AccountProblem("files_left", 500) from error
        with self.change() as db:
            db.execute("DELETE FROM accounts WHERE id = ? AND leaving", (account,))
        with self.writing:  # otherwise the name could be read in the journal until it is written over
            self.writer.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()

    def finish_removals(self) -> None:
        """Delete what a crash or a full disk left of closed accounts. Only the server does this, when it starts:
        another program could get in the way of one that is being removed just now."""
        for account, in self.read("SELECT id FROM accounts WHERE leaving"):
            try:
                self.remove_files(account)
            except AccountProblem as problem:
                log.error("Closed account %s: %s", account, problem)

    def folder(self, account: str) -> Path:
        """Where everything personal of an account is. Made if it is missing, but never for a closed account."""
        with self.writing:  # so that it cannot be closed between the question and the making
            if not self.writer.execute("SELECT 1 FROM accounts WHERE id = ? AND NOT leaving", (account,)).fetchone():
                raise AccountProblem("no_account", 404)
            make_private_folder(self.folders / account)
        return self.folders / account

    def drop_expired(self, db: sqlite3.Connection) -> None:
        """Forget what no longer works. Nothing depends on this: every question asks for the time as well."""
        now = self.clock()
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        db.execute("DELETE FROM links WHERE expires <= ?", (now,))
        db.execute("DELETE FROM devices WHERE created <= ?", (now - DEVICE_DAYS * DAY,))


# Parts of transactions

def get_account(db: sqlite3.Connection, account: str) -> Account:
    row = db.execute("SELECT id, name, role, created, blocked FROM accounts WHERE id = ? AND NOT leaving",
                     (account,)).fetchone()
    if not row:
        raise AccountProblem("no_account", 404)
    return make_account(row)


def keep_an_owner(db: sqlite3.Connection, leaves: Account) -> None:
    """Refuse to lose the last owner who can log in."""
    others = db.execute(f"SELECT count(*) FROM accounts WHERE role = ? AND id != ? AND {ACTIVE}",
                        (OWNER, leaves.id)).fetchone()[0]
    if leaves.is_owner and not others:
        raise AccountProblem("last_owner", 409)


def shut_out(db: sqlite3.Connection, account: str, keep: str = "") -> None:
    """End the sessions of an account, except the one to `keep`, and forget its browsers."""
    db.execute("DELETE FROM sessions WHERE account = ? AND id != ?", (account, keep))
    db.execute("DELETE FROM devices WHERE account = ?", (account,))


def drop_links(db: sqlite3.Connection, account: str) -> None:
    """Withdraw the links for an account, and those it made."""
    db.execute("DELETE FROM links WHERE account = ? OR made_by = ?", (account, account))


# Small helpers

def make_account(row) -> Account:
    account, name, role, created, blocked = row
    return Account(account, name, role, created, bool(blocked))


def new_token() -> str:
    """256 random bits that can stand in an address or a cookie."""
    return secrets.token_urlsafe(32)


def new_id() -> str:
    """A name for something, safe as a folder. Knowing it opens nothing."""
    return secrets.token_hex(8)


def digest(token: str) -> str:
    """What is stored of a token. A plain hash is enough: nobody can try 2^256 tokens."""
    return hashlib.sha256(token.encode("utf-8", "surrogatepass")).hexdigest()


def connect(file: Path) -> sqlite3.Connection:
    """A connection for several threads, with transactions that begin and end where this module says so."""
    return sqlite3.connect(file, timeout=PATIENCE, isolation_level=None, check_same_thread=False)


def make_private_folder(folder: Path) -> None:
    """A folder that only the user who runs Murmurink can open, whatever the computer's own rules say."""
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    folder.chmod(0o700)


def make_private_file(file: Path) -> None:
    """Made before SQLite does it, which would let others read it. Its -wal and -shm files take over the mode."""
    os.close(os.open(file, os.O_CREAT | os.O_RDWR, 0o600))
    file.chmod(0o600)


def flush(folder: Path) -> None:
    """Wait until what changed in a folder is on the disk."""
    handle = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(handle)
    finally:
        os.close(handle)
