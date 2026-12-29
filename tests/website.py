"""The site over HTTP for tests in a browser, with the database of the running test.

pytest-django's live server commits to the database and empties it afterwards, and with it the
first Wagtail page, which only a migration creates. This one stays inside the test's transaction.
Media files come in ranges, because browsers do not jump in a recording without them.
"""

import mimetypes
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from django.conf import settings
from django.contrib.staticfiles import finders
from django.db import connections
from django.test import Client


class Website:
    """``address`` is where it answers; ``delay`` slows down the pages, in seconds.

    ``cut`` is the byte of a recording at which the line breaks. Only its last bytes, where Safari looks
    for the end of the file, can still be had. With ``silent`` nothing can be had after the break.
    """

    def __init__(self) -> None:
        self.address = ""
        self.delay = 0.0
        self.cut: int | None = None
        self.silent = False


@contextmanager
def serve() -> Iterator[Website]:
    website, connection, turn = Website(), connections["default"], threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args: object) -> None: ...

        def answer(self, status: int, headers: dict[str, str], body: bytes) -> None:
            self.send_response(status)
            for name, value in {**headers, "Content-Length": str(len(body))}.items():
                self.send_header(name, value)
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:  # a recording that nobody listens to any more
                self.close_connection = True

        def file(self, path: Path) -> None:
            if not path.is_file():
                return self.answer(404, {"Content-Type": "text/plain"}, b"Not found")
            body = path.read_bytes()
            kind = "audio/wav" if body.startswith(b"RIFF") else mimetypes.guess_type(path.name)[0]
            headers = {"Content-Type": kind or "application/octet-stream", "Accept-Ranges": "bytes"}
            if match := re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range", "")):
                first, last = int(match[1]), min(int(match[2] or len(body)), len(body) - 1)
                headers["Content-Range"] = f"bytes {first}-{last}/{len(body)}"
                tail = first >= len(body) - 20_000 and not website.silent
                if website.cut and headers["Content-Type"].startswith("audio/") and not tail and last >= website.cut:
                    return self.break_off(headers, body[first : website.cut], last + 1 - first)
                self.answer(206, headers, body[first : last + 1])
            else:
                self.answer(200, headers, body)

        def break_off(self, headers: dict[str, str], body: bytes, promised: int) -> None:
            self.close_connection = True
            if body:
                self.send_response(206)
                for name, value in {**headers, "Content-Length": str(promised)}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)
                time.sleep(1)  # Safari drops what it has if the line breaks at once

        def page(self) -> None:
            time.sleep(website.delay)
            data = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            headers = {f"HTTP_{name.upper().replace('-', '_')}": value for name, value in self.headers.items()}
            with turn:
                connections["default"] = connection
                client = Client(raise_request_exception=False)
                kind = self.headers.get("Content-Type", "")
                response = client.generic(self.command, self.path, data, content_type=kind, **headers)
                body = b"" if self.command == "HEAD" else response.getvalue()
            sent = dict(response.items())
            sent.pop("Content-Length", None)
            for cookie in response.cookies.values():
                sent["Set-Cookie"] = cookie.OutputString()
            self.answer(response.status_code, sent, body)

        def do_GET(self) -> None:
            path = unquote(urlsplit(self.path).path)
            if path.startswith(settings.MEDIA_URL):
                self.file(Path(settings.MEDIA_ROOT, path.removeprefix(settings.MEDIA_URL)))
            elif path.startswith("/static/") and (found := finders.find(path.removeprefix("/static/"))):
                self.file(Path(found))
            else:
                self.page()

        do_POST = page

    server = ThreadingHTTPServer(("localhost", 0), Handler)
    server.daemon_threads = True
    connection.inc_thread_sharing()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    website.address = f"http://localhost:{server.server_port}"
    try:
        yield website
    finally:
        server.shutdown()
        server.server_close()
        with turn:  # the last page has been answered
            connection.dec_thread_sharing()
