from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web import browser_errors_api
from vocal_analyzer.web.app import create_app

REPORT_PATH = "/api/v1/browser-errors"


def test_browser_error_logs_code_and_path_without_query_or_message(client, caplog) -> None:
    response = client.post(
        REPORT_PATH,
        json={
            "code": "reference_exists",
            "message": "A reference named Private recording already exists.",
            "route": "/api/v1/references?key=private-key",
            "status": 409,
        },
        headers={"Origin": "http://testserver"},
    )

    assert response.status_code == 204
    assert response.content == b""
    assert caplog.messages == [
        "Browser error code=reference_exists route=/api/v1/references status=409"
    ]


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        ("/api/v1/references/Private%20recording?access_key=secret", "/api/v1/references/{name}"),
        ("/#recordings/Private%20recording?access_key=secret", "/#recordings"),
        ("/?view=compact#recordings/sample", "/#recordings"),
        ("/?view=compact#recordings?access_key=secret", "/#recordings"),
        ("/private-route", "unknown"),
    ],
)
def test_browser_error_logs_only_known_codes_and_routes(client, caplog, route, expected) -> None:
    response = client.post(
        REPORT_PATH, json={"code": "private-key", "message": "Private transcript", "route": route}
    )

    assert response.status_code == 204
    assert caplog.messages == [f"Browser error code=unknown route={expected} status=None"]


def test_browser_error_rejects_unknown_fields_without_logging(client, caplog) -> None:
    response = client.post(
        REPORT_PATH,
        json={"code": "error", "message": "", "route": "#practice", "audio": "private audio"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "validation_failed"
    assert "private audio" not in response.text
    assert caplog.messages == []


@pytest.mark.parametrize("extra", [{"message": "x" * 501}, {"status": "404"}])
def test_browser_error_rejects_invalid_fields_without_logging(client, caplog, extra) -> None:
    response = client.post(
        REPORT_PATH, json={"code": "error", "message": "", "route": "#practice", **extra}
    )

    assert response.status_code == 422
    assert caplog.messages == []


def test_browser_error_rejects_oversize_streams_without_logging(client, caplog) -> None:
    response = client.post(
        REPORT_PATH,
        content=iter([b'{"code":"error","message":"","route":"#practice"}', b" " * 8192]),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413
    assert caplog.messages == []


def test_browser_error_discards_interrupted_upload_without_logging(client, caplog) -> None:
    async def upload_then_disconnect(scope, receive, send) -> None:
        messages = iter(
            [
                {"type": "http.request", "body": b'{"code":"error"', "more_body": True},
                {"type": "http.disconnect"},
            ]
        )

        async def interrupted_receive() -> dict:
            return next(messages, {"type": "http.disconnect"})

        await client.app(scope, interrupted_receive, send)

    response = TestClient(upload_then_disconnect).post(REPORT_PATH)

    assert response.status_code == 204
    assert caplog.messages == []


def test_browser_error_reuses_origin_and_access_key_guards(caplog) -> None:
    client = TestClient(create_app(shared_secret="test-key"))
    report = {"code": "unhandledrejection", "message": "", "route": "#practice"}

    cross_origin = client.post(
        REPORT_PATH,
        json=report,
        headers={"Origin": "https://other.example", "X-Vocal-Auth": "test-key"},
    )
    no_key = client.post(REPORT_PATH, json=report, headers={"Origin": "http://testserver"})

    assert cross_origin.status_code == 403
    assert cross_origin.json()["code"] == "cross_site_request"
    assert no_key.status_code == 401
    assert no_key.json()["code"] == "auth_required"
    assert caplog.messages == []


def test_browser_error_rate_limit_resets_after_the_window(client, caplog, monkeypatch) -> None:
    now = 0.0
    monkeypatch.setattr(browser_errors_api, "monotonic", lambda: now)
    report = {"code": "error", "message": "", "route": "#practice"}

    assert [client.post(REPORT_PATH, json=report).status_code for _ in range(10)] == [204] * 10
    now = 59.0
    assert client.post(REPORT_PATH, json=report).status_code == 429
    assert len(caplog.messages) == 10
    now = 60.0
    assert client.post(REPORT_PATH, json=report).status_code == 204
    assert len(caplog.messages) == 11
