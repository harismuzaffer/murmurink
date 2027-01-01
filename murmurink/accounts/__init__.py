"""Accounts by invitation: who may use Murmurink on a server, and where each account's data is.

    accounts = Accounts(data)              opens or makes data/accounts.db
    link = accounts.invite(owner=True)     a link that works once; `link.token` is shown only now
    entry = accounts.join(link.token, "Sara", "a long password")
    session = accounts.find_session(entry.token)     None if it ended; fast, for every request
    folder = accounts.folder(session.account.id)     everything personal of this account

What went wrong for a reason that the user can act on is raised as an `AccountProblem`. A file that is not
a healthy database of this version raises `BadDatabase` when it is opened, and is never replaced.

Every method may be called from any thread and from several programs at once. `log_in`, `join`, `reset`,
`change_password` and `check_password` take a third of a second, because guessing must be slow; those that
change something wait for the disk. Only `find_session` and `knows_device` belong on an event loop.

This package knows nothing about HTTP except in `web.py`, which holds the routes. `python -m murmurink.accounts`
makes the first owner's link.
"""
from murmurink.accounts.problems import AccountProblem, BadDatabase
from murmurink.accounts.store import Account, Accounts, Entry, Link, Session

__all__ = ["Account", "AccountProblem", "Accounts", "BadDatabase", "Entry", "Link", "Session"]
