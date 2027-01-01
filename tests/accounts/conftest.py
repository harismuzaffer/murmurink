"""Fixtures for the account tests: a clock that tests set, and quick password hashes."""
import time

import pytest

from murmurink.accounts import Accounts, passwords

from account_tools import PASSWORD


class Clock:
    """Time that stands still until a test moves it."""

    def __init__(self):
        self.now = time.time()

    def __call__(self):
        return self.now


@pytest.fixture(autouse=True)
def quick_hashes(request, monkeypatch):
    """The real cost is measured in one test, marked by its name."""
    if "real_cost" not in request.node.name:
        monkeypatch.setattr(passwords, "COST", 16)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "data"
    folder.mkdir()
    return folder


@pytest.fixture
def accounts(folder, clock):
    accounts = Accounts(folder, clock)
    yield accounts
    accounts.close()


@pytest.fixture
def join(accounts):
    """Makes an account through an invitation."""
    def join(name, owner=False, password=PASSWORD):
        return accounts.join(accounts.invite(owner=owner).token, name, password)
    return join
