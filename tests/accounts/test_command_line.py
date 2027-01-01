"""python -m murmurink.accounts"""
import re

import pytest

from murmurink.accounts.__main__ import main

from account_tools import PASSWORD


def run(capsys, *arguments) -> str:
    main([str(one) for one in arguments])
    return capsys.readouterr().out


def test_from_the_first_owner_to_a_reset(accounts, folder, capsys):
    shown = run(capsys, "--data", folder, "--site", "khatt.example", "owner-link")
    token = re.search(r"https://khatt\.example/login#invite=(\S{43})\n", shown)[1]
    assert accounts.join(token, "Sara", PASSWORD).session.account.is_owner
    shown = run(capsys, "--data", folder, "reset-link", "sara")
    token = re.search(r"^/login#reset=(\S{43})$", shown, re.M)[1]
    assert "new password for Sara" in run(capsys, "--data", folder, "list")
    accounts.reset(token, "another password")
    shown = run(capsys, "--data", folder, "list")
    assert "Sara" in shown and "owner" in shown and "open link" not in shown


def test_mistakes(folder, tmp_path, capsys):
    for arguments, message in [
        (["--data", tmp_path / "typo", "owner-link"], "does not exist"),
        (["--data", folder, "list"], "There are no accounts"),
        (["--data", folder, "reset-link", "Sara"], "There are no accounts"),
    ]:
        with pytest.raises(SystemExit) as stopped:
            main([str(one) for one in arguments])
        assert message in str(stopped.value)
    assert list(folder.iterdir()) == []
    run(capsys, "--data", folder, "owner-link")
    with pytest.raises(SystemExit, match="does not exist"):
        main(["--data", str(folder), "reset-link", "Sara"])
