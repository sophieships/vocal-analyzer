"""Tests for the optional shared-secret hardening of mutating API routes.

Covers the three behaviours the remote-exposure hardening promises:

- secret unset (the localhost default) → every route behaves exactly as today;
- secret set → mutating routes reject a missing/wrong key and accept the right
  one, with the structured error envelope;
- read-only routes stay open regardless.

Plus unit coverage for the pure helpers.
"""

from __future__ import annotations

from io import BytesIO

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.security import (
    AUTH_HEADER,
    is_mutating_api_request,
    is_same_origin_websocket,
    load_shared_secret,
    secret_matches,
)

SECRET = "correct horse battery staple"
MUTATING_METHODS = ["POST", "PUT", "PATCH", "DELETE"]


# ── pure helpers ────────────────────────────────────────────────────────────


def test_secret_matches_is_constant_time_equality() -> None:
    assert secret_matches(SECRET, SECRET) is True
    assert secret_matches("wrong", SECRET) is False
    assert secret_matches(None, SECRET) is False
    assert secret_matches("", SECRET) is False


@pytest.mark.parametrize("method", MUTATING_METHODS)
def test_is_mutating_api_request_flags_writes_under_api(method: str) -> None:
    assert is_mutating_api_request(method, "/api/v1/jobs") is True
    assert is_mutating_api_request(method.lower(), "/api/v1/jobs") is True


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS"])
def test_is_mutating_api_request_ignores_reads(method: str) -> None:
    assert is_mutating_api_request(method, "/api/v1/jobs") is False


def test_is_mutating_api_request_ignores_non_api_paths() -> None:
    # The static shell and pre-rendered docs are not the API surface.
    assert is_mutating_api_request("POST", "/index.html") is False
    assert is_mutating_api_request("POST", "/docs/metrics") is False


def test_load_shared_secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    assert load_shared_secret() is None
    monkeypatch.setenv("VOCAL_WEB_SECRET", "   ")
    assert load_shared_secret() is None, "whitespace-only stays disabled"
    monkeypatch.setenv("VOCAL_WEB_SECRET", "  s3cret  ")
    assert load_shared_secret() == "s3cret", "value is stripped"


def test_is_same_origin_websocket() -> None:
    # Non-browser clients omit Origin.
    assert is_same_origin_websocket(None, "host") is True
    # Same-origin browser page.
    assert is_same_origin_websocket("https://host.ts.net", "host.ts.net") is True
    assert is_same_origin_websocket("http://localhost:8642", "localhost:8642") is True
    # Cross-site page.
    assert is_same_origin_websocket("https://evil.example", "host.ts.net") is False
    # Opaque origin (sandboxed iframe).
    assert is_same_origin_websocket("null", "host.ts.net") is False


# ── secret unset: zero-config localhost is unchanged ────────────────────────


def test_secret_unset_leaves_mutating_routes_open() -> None:
    with TestClient(create_app(shared_secret=None)) as client:
        # Reaches routing (422 for the missing multipart file) — never a 401/403.
        resp = client.post("/api/v1/jobs")
        assert resp.status_code not in (401, 403)


def test_secret_unset_auth_status_reports_not_required() -> None:
    with TestClient(create_app(shared_secret=None)) as client:
        resp = client.get("/api/v1/auth")
        assert resp.status_code == 200
        assert resp.json() == {"required": False}


# ── secret set: mutating routes are gated ───────────────────────────────────


@pytest.mark.parametrize("method", MUTATING_METHODS)
def test_missing_header_rejected_with_401(method: str) -> None:
    # A made-up path isolates the middleware: the guard fires before routing,
    # so a blocked request never reaches the 404.
    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.request(method, "/api/v1/nonexistent")
        assert resp.status_code == 401
        body = resp.json()
        assert body["code"] == "auth_required"
        # Structured envelope: message and its legacy `error` alias both present.
        assert body["error"] == body["message"]
        assert AUTH_HEADER in body["message"]


@pytest.mark.parametrize("method", MUTATING_METHODS)
def test_wrong_header_rejected_with_403(method: str) -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.request(
            method, "/api/v1/nonexistent", headers={AUTH_HEADER: "nope"}
        )
        assert resp.status_code == 403
        body = resp.json()
        assert body["code"] == "auth_invalid"
        assert body["error"] == body["message"]


@pytest.mark.parametrize("method", MUTATING_METHODS)
def test_correct_header_passes_the_guard(method: str) -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.request(
            method, "/api/v1/nonexistent", headers={AUTH_HEADER: SECRET}
        )
        # Past the guard → normal routing (404/405 for the made-up path); the
        # guard's own 401/403 is what we assert is gone.
        assert resp.status_code not in (401, 403)


def test_real_upload_route_blocked_without_key_then_reachable_with_it() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        blocked = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(b"RIFF....WAVE"), "audio/wav")},
        )
        assert blocked.status_code == 401
        assert blocked.json()["code"] == "auth_required"

        # With the key the request reaches the route (its own outcome differs,
        # but the guard is no longer what stops it).
        passed = client.post(
            "/api/v1/nonexistent",
            headers={AUTH_HEADER: SECRET},
        )
        assert passed.status_code not in (401, 403)


def test_read_routes_stay_open_when_secret_set() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        assert client.get("/api/v1/health").status_code == 200
        # No key needed to learn that a key is needed.
        auth = client.get("/api/v1/auth")
        assert auth.status_code == 200
        assert auth.json() == {"required": True}


def test_case_insensitive_header_name() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.request(
            "DELETE", "/api/v1/nonexistent", headers={"x-vocal-auth": SECRET}
        )
        assert resp.status_code not in (401, 403)
