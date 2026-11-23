"""The browser runtime build's archive fetch gives up on a stalled or truncated download,
retries it, and keeps only a verified archive."""

from __future__ import annotations

import hashlib
import importlib.util
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

BODY = b"pinned archive bytes"
PIN = hashlib.sha256(BODY).hexdigest()
STALL_SECONDS = 5


def load_archives():
    spec = importlib.util.spec_from_file_location(
        "runtime_archives", "web/browser-runtime/archives.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.READ_TIMEOUT_SECONDS = 0.2
    return module


@pytest.fixture
def host():
    """A local server that answers request n with faults[n] ("stall" sends part of the body
    and goes quiet, "truncate" sends part and closes) and the whole body after that."""
    released = threading.Event()
    state: dict = {"faults": [], "requests": 0}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            fault = (
                state["faults"][state["requests"]]
                if state["requests"] < len(state["faults"])
                else None
            )
            state["requests"] += 1
            self.send_response(200)
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()
            if fault is None:
                self.wfile.write(BODY)
                return
            self.wfile.write(BODY[:4])
            self.wfile.flush()
            if fault == "stall":
                released.wait(STALL_SECONDS)

        def log_message(self, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{server.server_port}/archive.tar"
    released.set()
    server.shutdown()
    server.server_close()


def files_in(directory: Path) -> list[str]:
    return sorted(p.name for p in directory.iterdir())


def test_a_host_that_stops_sending_fails_the_fetch_and_leaves_no_file(host, tmp_path) -> None:
    archives = load_archives()
    archives.ATTEMPTS = 2
    state, url = host
    state["faults"] = ["stall", "stall"]
    destination = tmp_path / "downloads" / "source.tar"

    with pytest.raises(TimeoutError):
        archives.fetch({"url": url, "sha256": PIN}, destination)

    assert state["requests"] == 2
    assert files_in(destination.parent) == []


@pytest.mark.parametrize("fault", ["stall", "truncate"])
def test_a_failed_first_download_is_retried_and_the_archive_kept(host, tmp_path, fault) -> None:
    archives = load_archives()
    state, url = host
    state["faults"] = [fault]
    destination = tmp_path / "downloads" / "source.tar"

    assert archives.fetch({"url": url, "sha256": PIN}, destination) == destination

    assert state["requests"] == 2
    assert destination.read_bytes() == BODY
    assert files_in(destination.parent) == ["source.tar"]


def test_every_download_truncated_leaves_no_file_a_later_run_would_trust(host, tmp_path) -> None:
    archives = load_archives()
    archives.ATTEMPTS = 2
    state, url = host
    state["faults"] = ["truncate", "truncate"]
    destination = tmp_path / "downloads" / "source.tar"

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        archives.fetch({"url": url, "sha256": PIN}, destination)

    assert files_in(destination.parent) == []
