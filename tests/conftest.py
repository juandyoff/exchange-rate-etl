import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

import pytest

from fxetl.config import Config


class FakeSources:
    """A local HTTP server that plays both sources and records the requests it gets."""

    def __init__(self):
        self.sunat = "25/12/2026|3.485|3.498|\n"
        self.bcrp = '[{"date":"2026-12-24","base":"USD","quote":"PEN","rate":3.4915}]'
        self.failures = []
        self.requests = []

    def reply(self, url):
        self.requests.append((url.path, {k: v[0] for k, v in parse_qs(url.query).items()}))
        if self.failures:
            return self.failures.pop(0), "try later"
        return 200, self.sunat if url.path == "/sunat" else self.bcrp


@pytest.fixture
def fake():
    return FakeSources()


@pytest.fixture
def config(fake, tmp_path):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            status, body = fake.reply(urlparse(self.path))
            self.send_response(status)
            self.send_header("Content-Length", str(len(body.encode())))
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    yield Config(
        db_path=tmp_path / "fx.sqlite",
        sunat_url=f"{base}/sunat",
        frankfurter_url=f"{base}/rates",
        timeout_seconds=5,
    )
    server.shutdown()
    server.server_close()
