"""Tests for the pre-built-HTML docs router and build pipeline."""

from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vocal_analyzer.web import docs_router as docs_router_module
from vocal_analyzer.web.app import create_app

APP_PAGE = Path(__file__).resolve().parents[2] / "src/vocal_analyzer/web/static/index.html"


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
    assert "Vocal Analyzer Docs" in response.text
    assert "swagger-ui" not in response.text
    assert "SwaggerUIBundle" not in response.text


def test_docs_index_slug_returns_html(client: TestClient) -> None:
    response = client.get("/docs/index")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")


def test_docs_unknown_slug_returns_404(client: TestClient) -> None:
    response = client.get("/docs/definitely-not-a-real-page")
    assert response.status_code == 404


def test_docs_rejects_path_traversal(client: TestClient) -> None:
    response = client.get("/docs/..%2F..%2Fetc%2Fpasswd")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "slug",
    [
        "../etc/passwd",
        "foo/bar",
        "foo.html",
        ".hidden",
        "-rf",
        "",
        "index.html",
        "page with space",
        "page\x00null",
    ],
)
def test_is_safe_slug_rejects_unsafe_input(slug: str) -> None:
    assert docs_router_module._is_safe_slug(slug) is False


@pytest.mark.parametrize(
    "slug",
    ["index", "speaker-similarity", "pitch", "f1_median", "Page-1"],
)
def test_is_safe_slug_accepts_allowlist(slug: str) -> None:
    assert docs_router_module._is_safe_slug(slug) is True


def test_docs_bare_path_returns_html_without_redirect(client: TestClient) -> None:
    """``/docs`` (no trailing slash) must serve the index directly, not redirect."""
    response = client.get("/docs", follow_redirects=False)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")

    assert "Vocal Analyzer Docs" in response.text
    assert "swagger-ui" not in response.text
    assert "SwaggerUIBundle" not in response.text


@pytest.mark.parametrize(
    "path, marker",
    [
        ("/api/docs", "SwaggerUIBundle"),
        ("/api/redoc", "redoc"),
        ("/api/openapi.json", '"openapi"'),
    ],
)
def test_api_documentation_paths(client: TestClient, path: str, marker: str) -> None:
    response = client.get(path)
    assert response.status_code == 200
    assert marker in response.text


def test_docs_manifest_returns_500_on_corrupt_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A malformed manifest.json degrades to 500 + empty object, never 200 with junk."""
    build_dir = tmp_path / "build"
    build_dir.mkdir()
    (build_dir / "manifest.json").write_text("not json", encoding="utf-8")
    monkeypatch.setattr(docs_router_module, "DOCS_BUILD_DIR", build_dir)

    app = create_app()
    client = TestClient(app)
    response = client.get("/docs/manifest.json")
    assert response.status_code == 500
    assert response.json() == {}


def test_build_docs_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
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
        "---\ntitle: Alpha\nslug: alpha\ncategory: reference\n---\n# Alpha\n",
        encoding="utf-8",
    )

    manifest = build_docs.build(source_root=src, build_root=dst)

    assert manifest == {"index": "Sample Index", "alpha": "Alpha"}
    assert (dst / "index.html").is_file()
    assert (dst / "alpha.html").is_file()
    monkeypatch.setattr(docs_router_module, "DOCS_BUILD_DIR", dst)
    response = TestClient(create_app()).get("/docs/manifest.json")
    assert response.status_code == 200
    assert response.json() == manifest


def test_docs_links_endpoint_returns_registry(client: TestClient) -> None:
    """/api/v1/docs-links must surface every entry in METRIC_DOCS."""
    from vocal_analyzer.web.docs_registry import METRIC_DOCS

    response = client.get("/api/v1/docs-links")
    assert response.status_code == 200
    body = response.json()
    assert isinstance(body, dict)
    for key, ref in METRIC_DOCS.items():
        assert body.get(key) == f"/docs/{ref}", (
            f"/api/v1/docs-links should map {key!r} to /docs/{ref}"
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


class _RailLinks(HTMLParser):
    """Collects the attributes of each link inside the app page's top rail."""

    def __init__(self) -> None:
        super().__init__()
        self._in_header = False
        self.links: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "header":
            self._in_header = True
        elif tag == "a" and self._in_header:
            self.links.append(dict(attrs))

    def handle_endtag(self, tag: str) -> None:
        if tag == "header":
            self._in_header = False


def test_rail_help_link_opens_the_user_guide(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app's Help link lands on the docs index the installed server serves.

    The browser build's Help link is followed end to end in
    tests/e2e/help-link.spec.mjs; the installed build serves the same app page.
    """
    from scripts import build_docs

    build_root = tmp_path / "en"
    build_docs.build(build_root=build_root)
    monkeypatch.setattr(docs_router_module, "DOCS_BUILD_DIR", build_root)
    rail = _RailLinks()
    rail.feed(APP_PAGE.read_text(encoding="utf-8"))
    (help_link,) = [link for link in rail.links if link.get("aria-label") == "Help"]
    assert "hidden" not in (help_link.get("class") or "").split()

    response = TestClient(create_app()).get(help_link["href"] or "")
    assert response.status_code == 200
    assert 'class="docs-sidebar"' in response.text
