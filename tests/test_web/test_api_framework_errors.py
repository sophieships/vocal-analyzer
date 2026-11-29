"""Framework-generated failures obey the same contract as route errors."""

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web.app import create_app


@pytest.mark.parametrize(
    "method,path,status,code",
    [
        ("GET", "/api/v1/nope", 404, "route_not_found"),
        ("POST", "/api/v1/health", 405, "method_not_allowed"),
        ("GET", "/api/v1/crash", 500, "internal_error"),
        ("GET", "/api/v1/sessions?limit=invalid", 422, "validation_failed"),
    ],
)
def test_framework_api_error_envelope(method, path, status, code) -> None:
    app = create_app()
    static = app.router.routes.pop()

    @app.get("/api/v1/crash")
    def crash():
        raise RuntimeError("private implementation detail")

    app.router.routes.append(static)
    response = TestClient(app, raise_server_exceptions=False).request(method, path)
    assert response.status_code == status
    payload = response.json()
    assert payload["code"] == code
    assert payload["message"] == payload["error"]
    assert "private implementation detail" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["permissions-policy"] == "microphone=(self), camera=(), geolocation=()"


def test_non_api_errors_keep_their_bodies() -> None:
    client = TestClient(create_app())
    assert client.get("/missing-static-file").json() == {"detail": "Not Found"}
    assert client.get("/docs/missing-page").json() == {"error": "Unknown docs page"}
    assert client.get("/").headers["x-content-type-options"] == "nosniff"


def test_https_shell_limits_socket_source_to_its_realtime_endpoint() -> None:
    client = TestClient(create_app(), base_url="https://localhost:9443")
    response = client.get("/")
    assert response.status_code == 200
    assert "connect-src 'self' wss://localhost:9443/api/v1/realtime/ws" in response.headers[
        "content-security-policy"
    ].split("; ")
