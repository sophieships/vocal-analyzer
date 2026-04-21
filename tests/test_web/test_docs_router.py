"""Tests for the pre-built-HTML docs router and build pipeline."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web import docs_router as docs_router_module
from vocal_analyzer.web.app import create_app


@pytest.fixture
def app():
    return create_app()


@pytest.fixture
def client(app):
    return TestClient(app)


def test_docs_index_returns_html(client: TestClient) -> None:
    response = client.get("/docs/")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "<html" in response.text.lower()


def test_docs_index_slug_returns_html(client: TestClient) -> None:
    response = client.get("/docs/index")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_docs_unknown_slug_returns_404(client: TestClient) -> None:
    response = client.get("/docs/definitely-not-a-real-page")
    assert response.status_code == 404


def test_docs_rejects_path_traversal(client: TestClient) -> None:
    # Dots and slashes must not survive the slug filter — if they did,
    # an attacker could read arbitrary files off the build directory.
    response = client.get("/docs/..%2F..%2Fetc%2Fpasswd")
    assert response.status_code == 404


def test_docs_manifest_returns_json(client: TestClient) -> None:
    response = client.get("/docs/manifest.json")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)


def test_docs_router_registered_before_static(app) -> None:
    """Ordering matters: StaticFiles(html=True) at ``/`` would shadow /docs."""
    routes = app.router.routes
    docs_positions = [
        i for i, route in enumerate(routes)
        if getattr(route, "path", "").startswith("/docs")
    ]
    static_positions = [
        i for i, route in enumerate(routes)
        if getattr(route, "name", None) == "static"
    ]
    assert docs_positions, "Expected at least one /docs route to be registered."
    assert static_positions, "Expected the root static mount to be registered."
    assert max(docs_positions) < min(static_positions), (
        "Docs routes must register before the root StaticFiles mount, "
        "otherwise /docs/* requests fall through to the static handler."
    )


def test_build_docs_round_trip(tmp_path: Path) -> None:
    """Running build_docs against a stub tree produces HTML + manifest."""
    from scripts import build_docs

    src = tmp_path / "en"
    dst = tmp_path / "build" / "en"
    src.mkdir(parents=True)
    (src / "index.md").write_text(
        "---\n"
        "title: Sample Index\n"
        "slug: index\n"
        "category: getting-started\n"
        "---\n"
        "# Sample Index\n\nBody paragraph.\n",
        encoding="utf-8",
    )
    (src / "alpha.md").write_text(
        "---\n"
        "title: Alpha\n"
        "slug: alpha\n"
        "category: reference\n"
        "---\n"
        "# Alpha\n",
        encoding="utf-8",
    )

    manifest = build_docs.build(source_root=src, build_root=dst)

    assert manifest == {"index": "Sample Index", "alpha": "Alpha"}
    assert (dst / "index.html").is_file()
    assert (dst / "alpha.html").is_file()
    manifest_file = json.loads((dst / "manifest.json").read_text())
    assert manifest_file == manifest


def test_docs_links_endpoint_returns_registry(client: TestClient) -> None:
    """/api/docs-links must surface every entry in METRIC_DOCS."""
    from vocal_analyzer.web.docs_registry import METRIC_DOCS

    response = client.get("/api/docs-links")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    for key, ref in METRIC_DOCS.items():
        assert body.get(key) == f"/docs/{ref}", (
            f"/api/docs-links should map {key!r} to /docs/{ref}"
        )


def test_docs_router_placeholder_when_build_missing(tmp_path, monkeypatch) -> None:
    """A fresh checkout without ``make docs`` still boots and shows a hint."""
    monkeypatch.setattr(
        docs_router_module,
        "DOCS_BUILD_DIR",
        tmp_path / "nonexistent",
    )
    app = create_app()
    client = TestClient(app)
    response = client.get("/docs/")
    assert response.status_code == 200
    assert "make docs" in response.text
