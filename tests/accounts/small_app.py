"""A small app around the account routes, with the real `guard` and headers of murmurink/server/app.py.

Started as a program it serves the login page for the browser tests.
"""
import argparse
from pathlib import Path

from aiohttp import web

from murmurink.accounts import Accounts
from murmurink.accounts.web import SESSION, connect
from murmurink.server.app import SITE, WEB, add_headers, explain_problems, guard

ENDED = web.AppKey("test_ended", list)


async def inside(request):
    """Stands for the app's own page."""
    account = request[SESSION].account
    return web.Response(text=f"<!DOCTYPE html><title>Inside</title><p id=who>{account.name}</p>", content_type="text/html")


async def mine(request):
    """Stands for everything else that is personal."""
    return web.json_response({"account": request[SESSION].account.id})


async def socket(request):
    answer = web.WebSocketResponse()
    await answer.prepare(request)
    await answer.send_str(request[SESSION].account.name)
    await answer.close()
    return answer


def small_app(accounts: Accounts, site: str = "") -> web.Application:
    """Connected the way that stage B will do it."""
    app = web.Application(middlewares=[guard, explain_problems])
    app[SITE] = site
    app[ENDED] = []

    async def ended(account):
        app[ENDED].append((account, [one["id"] for one in accounts.sessions(account)]))

    connect(app, accounts, ended)
    app.router.add_get("/", inside)
    app.router.add_get("/api/mine", mine)
    app.router.add_get("/ws", socket)
    app.router.add_static("/static", WEB)
    app.on_response_prepare.append(add_headers)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int)
    parser.add_argument("--data", type=Path)
    options = parser.parse_args()
    web.run_app(small_app(Accounts(options.data)), host="127.0.0.1", port=options.port, print=None)
