"""Helpers shared by the account tests."""
import threading

import pytest

from murmurink.accounts import AccountProblem

PASSWORD = "three green lamps"


def code_of(action, *given, **named) -> str:
    """The code of the problem that this raises."""
    with pytest.raises(AccountProblem) as problem:
        action(*given, **named)
    return problem.value.code


def at_once(*actions) -> list:
    """Run these at the same moment, each on its own thread; returns results and problem codes."""
    together, results = threading.Barrier(len(actions)), [None] * len(actions)

    def run(number, action):
        together.wait()
        try:
            results[number] = action()
        except AccountProblem as problem:
            results[number] = problem.code

    threads = [threading.Thread(target=run, args=pair) for pair in enumerate(actions)]
    [thread.start() for thread in threads]
    [thread.join(20) for thread in threads]
    return results
