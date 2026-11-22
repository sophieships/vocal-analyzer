"""The realtime WebSocket origin allowlist and access key.

The realtime WebSocket always refuses a page on another origin. When the shared
secret is configured it also needs the access key. With no secret a same-origin
page or a non-browser client connects with no key (the zero-config localhost path).
"""

from __future__ import annotations

import base64

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from vocal_analyzer.web.app import create_app

WS_PATH = "/api/v1/realtime/ws"
SECRET = "correct horse battery staple"
# TestClient's default base_url is http://testserver, so the request Host is
# "testserver" and a same-origin page would send Origin: http://testserver.
AUTH = "vocal-auth." + base64.urlsafe_b64encode(SECRET.encode()).decode().rstrip("=")
SAME_ORIGIN = "http://testserver"
CROSS_ORIGIN = "https://evil.example"


def _connect_ok(
    client: TestClient,
    headers: dict[str, str] | None,
    subprotocols: list[str] | None = None,
) -> None:
    """A connection the server admits past its origin and key check.

    The server accepts every handshake before it checks the origin and the key,
    so a refused connection also enters the context. Audio sent before ``start``
    is answered with a protocol error only by an admitted connection; a refused
    one is already closed with 1008, and the receive raises.
    """
    with client.websocket_connect(
        WS_PATH,
        headers=headers or {},
        subprotocols=["vocal-realtime", AUTH] if subprotocols is None else subprotocols,
    ) as ws:
        assert ws.accepted_subprotocol == "vocal-realtime"
        ws.send_bytes(b"\x00\x00\x00\x00")
        reply = ws.receive_json()
    assert reply["type"] == "error"
    assert reply["error"]["code"] == "realtime_protocol_error"


def _connect_rejected(
    client: TestClient,
    headers: dict[str, str] | None = None,
    subprotocols: list[str] | None = None,
) -> None:
    """A refused handshake is accepted, then closed with policy code 1008.

    Only an accepted socket delivers a close code to a browser, so the connect
    has to succeed: it is entered before ``pytest.raises`` — a handshake refused
    ahead of the accept would raise there and fail the test — and the first
    receive is what raises with 1008.
    """
    with (
        client.websocket_connect(
            WS_PATH,
            headers=headers or {},
            subprotocols=["vocal-realtime", AUTH] if subprotocols is None else subprotocols,
        ) as ws,
        pytest.raises(WebSocketDisconnect) as excinfo,
    ):
        ws.receive_text()
    assert excinfo.value.code == 1008


@pytest.mark.parametrize("origin", [CROSS_ORIGIN, "null"])
def test_secret_disabled_rejects_cross_origin(origin: str) -> None:
    with TestClient(create_app(shared_secret=None)) as client:
        _connect_rejected(client, {"origin": origin}, subprotocols=["vocal-realtime"])


def test_secret_disabled_allows_same_origin_without_a_key() -> None:
    with TestClient(create_app(shared_secret=None)) as client:
        _connect_ok(client, {"origin": SAME_ORIGIN}, subprotocols=["vocal-realtime"])


def test_secret_enabled_allows_same_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_ok(client, {"origin": SAME_ORIGIN})


def test_secret_enabled_allows_missing_origin() -> None:
    # Non-browser clients omit Origin but must still offer the credential.
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_ok(client, headers=None)


def test_secret_enabled_rejects_cross_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(client, {"origin": CROSS_ORIGIN})


def test_secret_enabled_rejects_opaque_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(client, {"origin": "null"})


def test_secret_enabled_rejects_forged_forwarded_host_match() -> None:
    # An attacker-controlled forwarded header must not bypass the real Host.
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(
            client,
            {"origin": "https://phone.tail.ts.net", "x-forwarded-host": "phone.tail.ts.net"},
        )


def test_secret_enabled_forwarded_host_does_not_admit_cross_origin() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(
            client,
            {"origin": CROSS_ORIGIN, "x-forwarded-host": "phone.tail.ts.net"},
        )


@pytest.mark.parametrize("protocols", [[], ["vocal-realtime"], ["vocal-auth.wrong"]])
def test_secret_enabled_rejects_missing_or_wrong_credential(protocols: list[str]) -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        _connect_rejected(client, subprotocols=protocols)


def test_handshake_for_a_foreign_host_is_refused() -> None:
    # A DNS-rebinding page: Host and Origin both name the attacker's domain. The handshake is
    # refused before it is accepted, so opening the connection raises.
    with (
        TestClient(create_app(shared_secret=None)) as client,
        pytest.raises(WebSocketDisconnect) as excinfo,
        client.websocket_connect(
            "ws://attacker.example:8642" + WS_PATH,
            headers={"origin": "http://attacker.example:8642"},
            subprotocols=["vocal-realtime"],
        ),
    ):
        pass
    assert excinfo.value.code == 1008
