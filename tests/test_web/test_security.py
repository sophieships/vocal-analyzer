"""Tests for the request guards on mutating API routes.

Covers the always-on same-origin write guard, and the three behaviors the
remote-exposure hardening promises:

- secret unset (the localhost default) → every route behaves exactly as today;
- secret set → mutating routes reject a missing/wrong key and accept the right
  one, with the structured error envelope;
- read-only routes stay open regardless.

Plus unit coverage for the pure helpers.
"""

from __future__ import annotations

import logging
from io import BytesIO
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import analysis_runtime, uploads
from vocal_analyzer.web.app import create_app
from vocal_analyzer.web.security import (
    AUTH_HEADER,
    is_mutating_api_request,
    is_same_origin,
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


def test_is_same_origin() -> None:
    # Non-browser clients omit Origin.
    assert is_same_origin(None, "host") is True
    # Same-origin browser page.
    assert is_same_origin("https://host.ts.net", "host.ts.net") is True
    assert is_same_origin("http://localhost:8642", "localhost:8642") is True
    # Cross-site page.
    assert is_same_origin("https://evil.example", "host.ts.net") is False
    # Opaque origin (sandboxed iframe).
    assert is_same_origin("null", "host.ts.net") is False


@pytest.mark.parametrize("secret", [None, SECRET])
def test_health_reports_only_guard_boolean(secret: str | None) -> None:
    with TestClient(create_app(shared_secret=secret)) as client:
        body = client.get("/api/v1/health").json()
    assert body == {"status": "ok", "shared_secret_enabled": secret is not None}


def test_load_shared_secret_warns_on_whitespace_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # A present-but-whitespace value is a deployment typo that silently
    # downgrades security — it must WARN, not just quietly disable.
    monkeypatch.setenv("VOCAL_WEB_SECRET", "   ")
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.web.security"):
        assert load_shared_secret() is None
    assert any("whitespace-only" in rec.message for rec in caplog.records)


def test_load_shared_secret_unset_does_not_warn(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.web.security"):
        assert load_shared_secret() is None
    assert not caplog.records


@pytest.mark.parametrize(
    ("secret", "expected"),
    [(None, "DISABLED"), (SECRET, "ENABLED")],
)
def test_create_app_logs_guard_posture(
    secret: str | None,
    expected: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # shared_secret=None falls through to the env read — pin it unset so the
    # DISABLED case is hermetic regardless of the developer's shell.
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    with caplog.at_level(logging.INFO, logger="vocal_analyzer.web.security"):
        create_app(shared_secret=secret)
    postures = [rec.message for rec in caplog.records if "write guard" in rec.message]
    assert len(postures) == 1
    assert expected in postures[0]
    # The secret itself must never be logged.
    if secret is not None:
        assert secret not in postures[0]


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


# ── always on: writes from another origin are refused ───────────────────────


@pytest.mark.parametrize("method", MUTATING_METHODS)
@pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost:3000", "null"])
def test_cross_site_write_refused_without_a_secret(
    method: str, origin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    with TestClient(create_app()) as client:
        resp = client.request(method, "/api/v1/nonexistent", headers={"Origin": origin})
        assert resp.status_code == 403
        assert resp.json()["code"] == "cross_site_request"


@pytest.mark.parametrize("method", MUTATING_METHODS)
@pytest.mark.parametrize("headers", [{}, {"Origin": "http://testserver"}])
def test_same_origin_or_originless_write_reaches_routing(
    method: str, headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    with TestClient(create_app()) as client:
        resp = client.request(method, "/api/v1/nonexistent", headers=headers)
        # Routing answers for the made-up path (405: only the static GET route matches).
        assert resp.status_code == 405


def test_cross_site_config_write_leaves_the_config_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("VOCAL_WEB_SECRET", raising=False)
    evil = {"Origin": "https://evil.example"}
    with TestClient(create_app()) as client:
        before = client.get("/api/v1/config").json()["goal_profile"]
        refused = client.put(
            "/api/v1/config", json={"goal_profile": "masculine_reference"}, headers=evil
        )
        assert refused.status_code == 403
        # Reads stay open to any origin.
        assert client.get("/api/v1/config", headers=evil).json()["goal_profile"] == before
        allowed = client.put(
            "/api/v1/config",
            json={"goal_profile": "masculine_reference"},
            headers={"Origin": "http://testserver"},
        )
        assert allowed.status_code == 200
        assert client.get("/api/v1/config").json()["goal_profile"] == "masculine_reference"


def test_cross_site_write_refused_even_with_the_access_key() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.post(
            "/api/v1/nonexistent",
            headers={AUTH_HEADER: SECRET, "Origin": "https://evil.example"},
        )
        assert resp.status_code == 403
        assert resp.json()["code"] == "cross_site_request"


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


# ── POST /auth/check: the key-verification no-op ────────────────────────────


def test_auth_check_verifies_the_key() -> None:
    with TestClient(create_app(shared_secret=SECRET)) as client:
        missing = client.post("/api/v1/auth/check")
        assert missing.status_code == 401
        assert missing.json()["code"] == "auth_required"

        wrong = client.post("/api/v1/auth/check", headers={AUTH_HEADER: "nope"})
        assert wrong.status_code == 403
        assert wrong.json()["code"] == "auth_invalid"

        right = client.post("/api/v1/auth/check", headers={AUTH_HEADER: SECRET})
        assert right.status_code == 200
        assert right.json() == {"ok": True}


def test_auth_check_open_when_secret_unset() -> None:
    # Graceful degradation: on a no-guard server the probe answers 200 for
    # anything ("this server accepts your writes").
    with TestClient(create_app(shared_secret=None)) as client:
        resp = client.post("/api/v1/auth/check")
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}


# ── multipart body streams intact through the middleware ────────────────────


def test_multipart_upload_with_key_streams_body_through_middleware(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A real authorized upload reaches the handler with its body intact.

    BaseHTTPMiddleware has a history of body-buffering quirks; the passing
    case must be proven on a genuine multipart POST, not only body-less
    requests. The analysis submit is stubbed out, but the upload write path
    is real — the artifact on disk must byte-match what was sent.
    """
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()
    store = JobStore(tmp_path / "jobstore")
    monkeypatch.setattr(uploads, "upload_dir", upload_dir)
    monkeypatch.setattr(analysis_runtime, "_job_store", store)
    monkeypatch.setattr(
        analysis_runtime,
        "_submit_analysis",
        lambda *_args, **_kwargs: SimpleNamespace(result=lambda: None),
    )
    # Hermetic config/prefs, mirroring the test_api client fixture: the plan
    # step resolves the effective profile via load_config()/load_preferences().
    monkeypatch.setattr(
        "vocal_analyzer.config.get_config_path",
        lambda: tmp_path / "config.toml",
    )
    monkeypatch.setattr(
        "vocal_analyzer.web.preferences.get_preferences_path",
        lambda: tmp_path / "preferences.json",
    )
    payload = b"RIFF" + bytes(range(256)) * 64 + b"WAVE"

    with TestClient(create_app(shared_secret=SECRET)) as client:
        resp = client.post(
            "/api/v1/jobs",
            files={"file": ("voice.wav", BytesIO(payload), "audio/wav")},
            headers={AUTH_HEADER: SECRET},
        )

    assert resp.status_code == 200, resp.text
    job_id = resp.json()["job_id"]
    job = store.get(job_id)
    assert job is not None
    audio = store.resolve_audio_path(job.id, job.audio_path)
    assert audio is not None
    assert audio.read_bytes() == payload


# ── Host allowlist: a page on another name that resolves to loopback ────────

REBOUND = "http://attacker.example:8642"


def test_backup_read_for_a_foreign_host_is_refused() -> None:
    # A DNS-rebinding page sends its own name as Host and as Origin.
    with TestClient(create_app(shared_secret=None), base_url=REBOUND) as client:
        resp = client.get("/api/v1/backup", headers={"Origin": REBOUND})
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "host_not_allowed"
    assert body["error"] == body["message"]
    assert "attacker.example" in body["message"]


def test_write_for_a_foreign_host_is_refused_and_changes_nothing(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    monkeypatch.setattr("vocal_analyzer.config.get_config_path", lambda: config_path)
    with TestClient(create_app(shared_secret=None), base_url=REBOUND) as rebound:
        refused = rebound.put(
            "/api/v1/config",
            json={"goal_profile": "masculine_reference"},
            headers={"Origin": REBOUND},
        )
    assert refused.status_code == 400
    assert refused.json()["code"] == "host_not_allowed"
    assert not config_path.exists()


@pytest.mark.parametrize(
    "base_url",
    ["http://127.0.0.1:8642", "http://localhost:9000", "http://[::1]:8642", "http://LOCALHOST."],
)
def test_loopback_names_on_any_port_are_served(base_url: str) -> None:
    with TestClient(create_app(shared_secret=None), base_url=base_url) as client:
        assert client.get("/api/v1/health").status_code == 200


def test_configured_host_is_served_and_others_are_not() -> None:
    app = create_app(shared_secret=None, allowed_hosts=["Phone.Tail.ts.net"])
    with TestClient(app, base_url="https://phone.tail.ts.net") as client:
        assert client.get("/api/v1/health").status_code == 200
    with TestClient(app, base_url="https://laptop.tail.ts.net") as client:
        assert client.get("/api/v1/health").status_code == 400


def test_allowed_hosts_env_is_read_when_no_list_is_passed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("VOCAL_ALLOWED_HOSTS", "phone.tail.ts.net, 192.168.1.20")
    app = create_app(shared_secret=None)
    with TestClient(app, base_url="http://192.168.1.20:8642") as client:
        assert client.get("/api/v1/health").status_code == 200
    with TestClient(app, base_url="https://phone.tail.ts.net") as client:
        assert client.get("/api/v1/health").status_code == 200
    with TestClient(app, base_url="http://attacker.example") as client:
        assert client.get("/api/v1/health").status_code == 400
