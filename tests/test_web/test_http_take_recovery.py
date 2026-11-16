"""A recovered Practice take saved through the HTTP operations against the FastAPI app (#948).

The TypeScript recovery and HTTP adapter run under tsx and reach the app through a local
HTTP server that hands each request to the ``client`` fixture's TestClient, so the app runs
with that fixture's isolated job store and settings.
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from vocal_analyzer.web import analysis_runtime


def _bridge(client):
    class Forward(BaseHTTPRequestHandler):
        def _forward(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length) if length else None
            headers = {
                key: value
                for key, value in self.headers.items()
                if key.lower() in ("content-type", "accept")
            }
            response = client.request(self.command, self.path, content=body, headers=headers)
            self.send_response(response.status_code)
            for key, value in response.headers.items():
                if key.lower() not in ("content-length", "transfer-encoding", "connection"):
                    self.send_header(key, value)
            self.send_header("Content-Length", str(len(response.content)))
            self.end_headers()
            self.wfile.write(response.content)

        def log_message(self, *_args) -> None:
            pass

    # The handler answers a method through its ``do_<METHOD>`` attribute.
    for method in ("GET", "HEAD", "POST", "DELETE"):
        setattr(Forward, f"do_{method}", Forward._forward)
    return ThreadingHTTPServer(("127.0.0.1", 0), Forward)


@pytest.mark.requires_node
@pytest.mark.live_python
def test_saving_a_recovered_take_whose_record_was_deleted_leaves_no_analysis(
    client, tmp_path, monkeypatch
):
    monkeypatch.setattr(
        "vocal_analyzer.web.practice_records.get_practice_path",
        lambda: tmp_path / "practice.db",
    )
    server = _bridge(client)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        completed = subprocess.run(
            ["node_modules/.bin/tsx", "--test", "tests/test_web/http-take-recovery.test.ts"],
            capture_output=True,
            text=True,
            env={
                **os.environ,
                "VA_HTTP_ORIGIN": f"http://127.0.0.1:{server.server_address[1]}",
            },
        )
    finally:
        server.shutdown()
        server.server_close()
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert re.search(r"^\S+ pass 1$", completed.stdout, re.MULTILINE), completed.stdout

    assert analysis_runtime._get_job_store().list() == ([], None)
    assert client.get("/api/v1/sessions").json()["items"] == []
    assert client.get("/api/v1/practice-records").json()["items"] == []
