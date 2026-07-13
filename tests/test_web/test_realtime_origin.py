"""The realtime WebSocket origin allowlist (remote-exposure hardening).

When the shared secret is configured, the realtime WebSocket accepts a
handshake only from a same-origin page (or a header-less non-browser client).
With no secret it stays wide open, preserving the zero-config localhost path.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from vocal_analyzer.web.app import create_app

WS_PATH = "/api/v1/realtime/ws"
SECRET = "correct horse battery staple"
# TestClient's default base_url is http://testserver, so the request Host is
# "testserver" and a same-origin page would send Origin: http://testserver.
SAME_ORIGIN = "http://testserver"
CROSS_ORIGIN = "https://evil.example"


def _connect_ok(client: TestClient, headers: dict[str, str] | None) -> None:
    """A handshake that must be accepted — enter the context, then close."""
    with client.websocket_connect(WS_PATH, headers=headers or {}) as ws:
        ws.close()


def _connect_rejected(client: TestClient, headers: dict[str, str]) -> None:
    """A refused handshake is accepted then closed with 1008 (policy violation).

    Accept-then-close (rather than rejecting the handshake outright) is what
    delivers the 1008 code to a browser's ``onclose`` — a pre-accept rejection
    surfaces as an opaque 1006 the client cannot attribute to origin policy.
    """
    with (
        pytest.raises(WebSocketDisconnect) as excinfo,
        client.websocket_connect(WS_PATH, headers=headers) as ws,
    ):
        ws.receive_text()
    assert excinfo.value.code == 1008


def test_secret_disabled_allows_cross_origin() -> None:
    # No secret: the origin check is inert, so even a cross-site Origin connects
    # (localhost dev / the existing test clients keep working unchanged).
    with TestClient(create_app(shared_secret=None)) as client:
        _connect_ok(client, {"origin": CROSS_ORIGIN})


def test_secret_enabled_allows_same_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_ok(client, {"origin": SAME_ORIGIN})


def test_secret_enabled_allows_missing_origin() -> None:
    # Non-browser clients (the CLI, python-websockets, the other realtime tests)
    # send no Origin header and must stay allowed.
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_ok(client, headers=None)


def test_secret_enabled_rejects_cross_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(client, {"origin": CROSS_ORIGIN})


def test_secret_enabled_rejects_opaque_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(client, {"origin": "null"})


def test_secret_enabled_allows_forwarded_host_match() -> None:
    # A proxy that rewrites Host but forwards the browser-facing host in
    # X-Forwarded-Host must not break a legitimate same-origin handshake.
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_ok(
            client,
            {"origin": "https://phone.tail.ts.net", "x-forwarded-host": "phone.tail.ts.net"},
        )


def test_secret_enabled_forwarded_host_does_not_admit_cross_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(
            client,
            {"origin": CROSS_ORIGIN, "x-forwarded-host": "phone.tail.ts.net"},
        )
