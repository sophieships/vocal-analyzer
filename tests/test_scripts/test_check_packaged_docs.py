from __future__ import annotations

import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import HTTPError

import pytest

from scripts.check_packaged_docs import wait_for_health


class _Server(ThreadingHTTPServer):
    statuses: list[int]
    requests: list[str]


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def do_GET(self) -> None:
        self.server.requests.append(self.path)
        statuses = self.server.statuses
        self.send_response(statuses.pop(0) if len(statuses) > 1 else statuses[0])
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def server() -> Iterator[_Server]:
    httpd = _Server(("127.0.0.1", 0), _Handler)
    httpd.requests = []
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield httpd
    httpd.shutdown()
    httpd.server_close()


def _base(httpd: _Server) -> str:
    return f"http://127.0.0.1:{httpd.server_address[1]}"


def test_waits_until_health_answers_200(server: _Server) -> None:
    server.statuses = [503, 503, 200]
    wait_for_health(_base(server), seconds=10)
    assert server.requests == ["/api/v1/health"] * 3


def test_fails_when_health_never_answers_200(server: _Server) -> None:
    server.statuses = [503]
    with pytest.raises(HTTPError) as error:
        wait_for_health(_base(server), seconds=0)
    assert error.value.code == 503
