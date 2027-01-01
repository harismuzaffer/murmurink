"""The page as the Android app has it: only files, and no Murmurink server behind them.

The server here knows the page's own files and nothing else, and notes every request. With `native=True` the page finds
`khattNative` as in the app, and gets the stand-in native_stand_in.js for the phone's programs. Otherwise it works with those
of the browser (web/engine/browser-parts.js).
"""
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from murmurink.server.app import ENGINE_FILES, HEADERS, LEARNING_FILES, WEB

HERE = Path(__file__).parent
NATIVE = "/static/engine/native-engine.js"
FOLDERS = {"/static/": WEB, "/engine-files/": ENGINE_FILES, "/learning-files/": LEARNING_FILES}
POLICY = HEADERS["Content-Security-Policy"] + "; script-src 'self' 'wasm-unsafe-eval'"


class DeviceFiles:
    """Serves the files for one test. `extra` holds more of them, by address; `requests` what was asked for."""

    def __init__(self, extra: dict[str, Path], isolated: bool = False):
        self.extra = {NATIVE: HERE / "native_stand_in.js"} | extra
        # A WebView cannot share memory between threads. Firefox can, with these headers; it is only faster.
        self.headers = HEADERS | {"Content-Security-Policy": POLICY, "Cache-Control": "no-cache"} | (
            {"Cross-Origin-Opener-Policy": "same-origin", "Cross-Origin-Embedder-Policy": "require-corp"} if isolated else {})
        self.requests = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, self))
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.address = f"http://127.0.0.1:{self.server.server_port}/"

    def find(self, path: str) -> Path | None:
        if path == "/":
            return WEB / "index.html"
        if path in self.extra:
            return self.extra[path]
        for prefix, folder in FOLDERS.items():
            file = (folder / path.removeprefix(prefix)).resolve()
            if path.startswith(prefix) and file.is_relative_to(folder.resolve()) and file.is_file():
                return file
        return None

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class Handler(SimpleHTTPRequestHandler):
    """Gives a known file, or 404."""

    protocol_version = "HTTP/1.1"
    extensions_map = SimpleHTTPRequestHandler.extensions_map | {".js": "text/javascript", ".woff2": "font/woff2"}

    def __init__(self, files: DeviceFiles, *given):
        self.files = files
        super().__init__(*given)

    def do_GET(self):
        path = self.path.split("?")[0]
        file = self.files.find(path)
        self.files.requests.append((self.command, self.path, file is not None))
        content = file.read_bytes() if file else b""
        self.send_response(200 if file else 404)
        self.send_header("Content-Type", self.guess_type(str(file)) if file else "text/plain")
        self.send_header("Content-Length", str(len(content)))
        for name, value in self.files.headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(content)

    def refuse(self):
        self.files.requests.append((self.command, self.path, False))
        self.send_error(405)

    do_POST = do_PUT = do_PATCH = do_DELETE = refuse

    def log_message(self, *_):
        pass
