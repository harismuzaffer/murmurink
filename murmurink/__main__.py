"""Start Murmurink: `uv run python -m murmurink`, then open the address it prints."""
import argparse
import errno
import logging
import os
import socket
import sys
from pathlib import Path

# For the harakat, whose small matrices gain nothing from more threads. A second one would also run at normal priority and
# take time from the speech engine. numpy reads this on import.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

from aiohttp import web  # noqa: E402

from murmurink import parts  # noqa: E402
from murmurink.accounts import Accounts, BadDatabase  # noqa: E402
from murmurink.handwriting import HandwritingMethod  # noqa: E402
from murmurink.server import on_device  # noqa: E402
from murmurink.server.app import create_app  # noqa: E402
from murmurink.speech import SpeechEngine  # noqa: E402

PROJECT = Path(__file__).resolve().parents[1]


def main() -> None:
    """Load the speech engine and serve the page."""
    options = read_options()
    check_port(options.port)  # before the speech model, which takes seconds to load
    if options.on_device:
        run(on_device.create_app(options.site), options)
        return
    accounts = open_accounts(options)
    try:
        engine = parts.SpeechEngine()
    except parts.SpeechError as error:
        sys.exit(f"Murmurink could not start. {error}")
    serve(engine, parts.handwriting, options, accounts)


def read_options() -> argparse.Namespace:
    """The command line."""
    parser = argparse.ArgumentParser(prog="murmurink", description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data", type=Path, default=PROJECT / "data", help="folder for saved handwritings")
    parser.add_argument("--site", default="", help="public name, when an HTTPS proxy on this machine passes requests on")
    parser.add_argument("--accounts", action="store_true",
                        help="ask everybody to log in; python -m murmurink.accounts makes the first link")
    parser.add_argument("--on-device", action="store_true",
                        help="only hand out files: speech, texts and handwritings stay in the visitor's browser (docs/tickets/O3.md)")
    options = parser.parse_args()
    if options.on_device and options.accounts:
        parser.error("--on-device keeps nothing on the server, so there is nothing to log in to: leave out --accounts")
    return options


def open_accounts(options: argparse.Namespace) -> Accounts | None:
    """The accounts, if this Murmurink has any. One that cannot read them must not start without a login."""
    if not options.accounts:
        return None
    try:
        return Accounts(options.data)
    except (BadDatabase, OSError) as error:
        sys.exit(f"Murmurink could not start. {error}")


def check_port(port: int) -> None:
    """Stop with a clear message if the port is taken, most likely by Murmurink itself."""
    with socket.socket() as trial:
        trial.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)  # as the server does
        try:
            trial.bind(("127.0.0.1", port))
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            sys.exit(f"Port {port} is in use. Murmurink may be running already: open http://127.0.0.1:{port}, "
                     "or start it with another --port.")


def serve(engine: SpeechEngine, method: HandwritingMethod, options: argparse.Namespace,
          accounts: Accounts | None = None) -> None:
    """Serve the page with everything behind it."""
    app = create_app(engine, method, options.data, options.site, parts.harakat, parts.phrases, parts.slips,
                     accounts)
    run(app, options)


def run(app: web.Application, options: argparse.Namespace) -> None:
    """Answer requests, on this computer only, until the program is stopped."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # One log line per ink picture would drown everything else.
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
    # shutdown_timeout: do not wait a minute for a browser tab that keeps its connection open.
    web.run_app(app, host="127.0.0.1", port=options.port, shutdown_timeout=2,
                print=lambda _: print(f"Murmurink is running. Open http://127.0.0.1:{options.port}", flush=True))


if __name__ == "__main__":
    main()
