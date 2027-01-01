"""Accounts from the command line, for whoever runs the server.

    python -m murmurink.accounts --data FOLDER --site NAME owner-link
    python -m murmurink.accounts --data FOLDER --site NAME reset-link "Sara"
    python -m murmurink.accounts --data FOLDER list
    python -m murmurink.accounts --data FOLDER adopt "Sara"     brings what was saved before there were accounts

The links are secret: whoever opens one first gets in. They work once, an owner's link for 7 days and a
password link for 24 hours. It is safe to run this while the server runs, as the same user as the server.
"""
import argparse
import sys
import time
from pathlib import Path

from murmurink.accounts import AccountProblem, Accounts, BadDatabase, Link
from murmurink.accounts.adopt import CannotAdopt, adopt


def main(arguments: list[str] | None = None) -> None:
    """Do what the command line asks."""
    options = read_options(arguments)
    # A mistyped folder must not quietly become a new, empty list.
    if not options.data.is_dir():
        sys.exit(f"The folder {options.data} does not exist.")
    if options.command != "owner-link" and not (options.data / "accounts.db").exists():
        sys.exit(f"There are no accounts in {options.data}.")
    try:
        accounts = Accounts(options.data)
    except (BadDatabase, OSError) as error:
        sys.exit(str(error))
    try:
        run(accounts, options)
    except (AccountProblem, CannotAdopt, OSError) as problem:
        sys.exit(str(problem))
    finally:
        accounts.close()


def read_options(arguments: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m murmurink.accounts", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, required=True, help="the server's data folder")
    parser.add_argument("--site", default="", help="public name of the server, for whole links")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("owner-link", help="a link that makes an account for an owner; replaces the last one")
    commands.add_parser("reset-link", help="a link to a new password").add_argument("name")
    commands.add_parser("adopt", help="copy the handwritings and own words from before the accounts into this account; "
                        "the old ones stay").add_argument("name")
    commands.add_parser("list", help="all accounts and open links")
    return parser.parse_args(arguments)


def run(accounts: Accounts, options: argparse.Namespace) -> None:
    if options.command == "owner-link":
        show(accounts.invite(owner=True), options.site)
    elif options.command == "reset-link":
        show(accounts.reset_link(accounts.find_name(options.name).id), options.site)
    elif options.command == "adopt":
        adopt(options.data, accounts.folder(accounts.find_name(options.name).id), check_handwriting, print)
        print("The old files are still where they were.")
    else:
        show_all(accounts)


def check_handwriting(folder: Path) -> None:
    """Load a handwriting and draw a word with it."""
    from murmurink.parts import handwriting  # only here, because it takes a second to load
    if not handwriting.load(folder).draw_word("سلام", 0).png:
        raise ValueError("it draws nothing")


def show(link: Link, site: str) -> None:
    """Print a new link, the only time that its secret part is known."""
    print(f"Works once, until {when(link.expires)}. Whoever opens it first gets in:")
    print(f"https://{site}{link.address}" if site else link.address)


def show_all(accounts: Accounts) -> None:
    for account in accounts.all():
        blocked = ", blocked" if account.blocked else ""
        print(f"{account.id}  {account.name}  ({account.role}{blocked}, since {when(account.created)})")
    for link in accounts.open_links():
        kind = "new password for " + link.name if link.kind == "reset" else f"invitation for a new {link.role}"
        print(f"open link {link.id}: {kind}, until {when(link.expires)}{', ' + link.note if link.note else ''}")


def when(seconds: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(seconds))


if __name__ == "__main__":
    main()
