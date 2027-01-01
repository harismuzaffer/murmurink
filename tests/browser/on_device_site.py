"""The website as `python -m murmurink --on-device` gives it, with a recorder between it and Firefox.

Firefox reaches everything through the recorder, as through a company's proxy, so a request to any other address is seen as
well. It can also be slow, or lose the connection.
"""
import re
import shutil
import threading
import time
from dataclasses import dataclass, field
from functools import partial
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from conftest import FAKE_MICROPHONE, PROJECT, REAL_PARTS, Server
from murmurink.server.on_device import HEADERS

PIECE = 64 * 1024
# Firefox asks the user whether to keep the data. This answers the question with yes.
KEEP = {"dom.storageManager.prompt.testing": True, "dom.storageManager.prompt.testing.allow": True}


@dataclass
class Asked:
    """One request, with everything that it carried."""
    method: str
    address: str
    headers: dict
    body: bytes = field(repr=False)
    status: int = 0
    size: int = 0  # bytes of the answer

    @property
    def path(self) -> str:
        return urlsplit(self.address).path


class Site:
    """The server, the recorder and the address of the page. `web` is another folder in the place of web/."""

    def __init__(self, data: Path, *options: str, web: Path | None = None):
        self.asked: list[Asked] = []
        self.is_cut = False  # no connection any more
        self.password = ""  # what the header Authorization must be, as behind the web server's own password
        self.pause = 0.0  # seconds after each 64 kB
        self.replaced: dict[str, bytes | None] = {}  # by a pattern of the address: other content, or None for 404
        environment = {"KHATT_WEB": str(web)} if web else {}
        self.server = Server(data, "on_device_app" if web else REAL_PARTS, environment, "--on-device", *options)
        self.address = self.server.address + "/"
        self.recorder = ThreadingHTTPServer(("127.0.0.1", 0), partial(Recorder, self))
        self.recorder.daemon_threads = True
        threading.Thread(target=self.recorder.serve_forever, daemon=True).start()

    @property
    def proxy(self) -> dict:
        return {"server": f"http://127.0.0.1:{self.recorder.server_port}"}

    def paths(self) -> list[str]:
        return [one.path for one in self.asked]

    def stop(self) -> None:
        self.recorder.shutdown()
        self.recorder.server_close()
        self.server.stop()


class Recorder(BaseHTTPRequestHandler):
    """Notes a request, and passes it on if it is for the site."""

    protocol_version = "HTTP/1.1"

    def __init__(self, site: Site, *given):
        self.site = site
        super().__init__(*given)

    def take(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        asked = Asked(self.command, self.path, dict(self.headers), body)
        self.site.asked.append(asked)
        if self.site.is_cut or not self.path.startswith(self.site.address):
            self.close_connection = True  # as if there were nobody
            return
        if self.site.password and self.headers.get("Authorization") != self.site.password:
            asked.status = 401
            self.answer(asked, {"WWW-Authenticate": 'Basic realm="Murmurink"', "Content-Length": "0"}, [])
            return
        for pattern, content in self.site.replaced.items():
            if re.search(pattern, asked.path):
                asked.status = 404 if content is None else 200
                kind = "text/javascript" if asked.path.endswith(".js") else "application/octet-stream"
                self.answer(asked, HEADERS | {"Content-Type": kind, "Content-Length": str(len(content or b""))}, [content or b""])
                return
        self.pass_on(asked)

    def pass_on(self, asked: Asked) -> None:
        parts = urlsplit(asked.address)
        connection = HTTPConnection(parts.hostname, parts.port, timeout=30)
        try:
            path = asked.path + (f"?{parts.query}" if parts.query else "")
            connection.request(asked.method, path, asked.body or None, asked.headers)
            response = connection.getresponse()
            asked.status = response.status
            headers = {name: value for name, value in response.getheaders() if name.lower() != "connection"}
            self.answer(asked, headers, iter(partial(response.read, PIECE), b""))
        except (OSError, HTTPException):
            self.close_connection = True  # Firefox has left, for example after "Cancel"
        finally:
            connection.close()

    def answer(self, asked: Asked, headers: dict, pieces) -> None:
        self.send_response_only(asked.status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        for piece in pieces:
            if self.site.is_cut:
                self.close_connection = True
                return
            self.wfile.write(piece)
            asked.size += len(piece)
            time.sleep(self.site.pause)

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = do_CONNECT = take

    def log_message(self, *_):
        pass


def way(site: Site, **preferences) -> dict:
    """For playwright's launch(): a Firefox that has no other way out than the recorder."""
    recorded = {"network.proxy.allow_hijacking_localhost": True}
    return {"proxy": site.proxy, "firefox_user_prefs": FAKE_MICROPHONE | KEEP | recorded | preferences}


def copy_of_web(folder: Path) -> Path:
    """A copy of web/ that a test may change, for a new version."""
    shutil.copytree(PROJECT / "web", folder)
    return folder
