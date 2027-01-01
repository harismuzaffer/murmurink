"""Limits against guessing."""
import pytest

from murmurink.accounts import AccountProblem, limits
from murmurink.accounts.limits import Limit, take_all


def test_tries_run_out_and_come_back_one_by_one(clock):
    limit = Limit(3, 60, clock)
    for _ in range(3):
        assert limit.wait("sara") == 0
        limit.take("sara")
    assert limit.wait("sara") == 60
    assert limit.wait("omar") == 0
    clock.now += 60
    assert limit.wait("sara") == 0
    limit.take("sara")
    assert limit.wait("sara") == 60
    clock.now += 10_000
    limit.take("sara")
    limit.take("sara")
    assert limit.wait("sara") == 0


def test_a_success_costs_nothing(clock):
    limit = Limit(2, 60, clock)
    for _ in range(20):
        take_all((limit, "sara"))
        limit.give_back("sara")
    assert limit.wait("sara") == 0


def test_a_success_does_not_forgive_wrong_tries(clock):
    """Otherwise somebody with an account could log in to it between guesses at others."""
    limit = Limit(2, 60, clock)
    limit.take("address")
    limit.take("address")
    clock.now += 60
    take_all((limit, "address"))
    limit.give_back("address")
    limit.take("address")
    assert limit.wait("address") > 0


def test_a_refused_try_uses_up_nothing(clock):
    empty, full = Limit(1, 60, clock), Limit(5, 60, clock)
    empty.take("name")
    with pytest.raises(AccountProblem) as problem:
        take_all((full, "address"), (empty, "name"))
    assert problem.value.as_dict()["seconds"] == 60
    assert "address" not in full.free_at


def test_memory_stays_small_and_the_worst_are_remembered(clock, monkeypatch):
    monkeypatch.setattr(limits, "MAX_KEYS", 100)
    limit = Limit(3, 60, clock)
    for _ in range(3):
        limit.take("attacked")
    for number in range(1000):
        limit.take(number)
        assert len(limit.free_at) <= 100
    assert limit.wait("attacked") > 0
