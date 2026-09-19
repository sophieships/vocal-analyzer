"""FastAPI router that serves the pre-built user-facing docs site.

The Markdown → HTML render happens offline via ``scripts/build_docs.py``
(wired into ``make docs``). At request time this module just reads files
from ``docs/user/build/en/`` and ships them as ``text/html``. Keeping the
rendering out of the hot path is what lets the ``mistune`` dependency live
in the ``docs`` dependency group instead of the production ``web`` extra.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import HTMLResponse, JSONResponse, Response

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCS_BUILD_DIR = REPO_ROOT / "docs" / "user" / "build" / "en"

_SLUG_ALLOWED = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")

_PLACEHOLDER_HTML = (
    "<!DOCTYPE html>\n"
    '<html lang="en"><head><meta charset="UTF-8">'
    "<title>Vocal Analyzer Docs</title></head><body>"
    '<main class="docs-content">'
    "<h1>Vocal Analyzer Docs</h1>"
    "<p>The docs site has not been built yet. Run "
    "<code>make docs</code> in the repo root and reload this page.</p>"
    "</main></body></html>\n"
)


docs_router = APIRouter(tags=["docs"])


def _is_safe_slug(slug: str) -> bool:
    """Guard the filesystem read against path-traversal payloads.

    Upper- and lower-case letters, digits, hyphen and underscore are accepted.
    Slashes, dots, and leading dashes are rejected so a user can't coax the
    router into serving files outside the docs build directory.
    """
    if not slug or slug.startswith("-"):
        return False
    return all(ch in _SLUG_ALLOWED for ch in slug)


def _serve_slug(slug: str) -> Response:
    if not _is_safe_slug(slug):
        return JSONResponse({"error": "Unknown docs page"}, status_code=404)

    html_path = DOCS_BUILD_DIR / f"{slug}.html"
    if html_path.is_file():
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    # On a fresh checkout the build output doesn't exist yet. Show a hint
    # for the landing page only — unknown slugs must still 404 so typos
    # and crawlers don't all resolve to the same placeholder page.
    if slug == "index" and not DOCS_BUILD_DIR.exists():
        return HTMLResponse(_PLACEHOLDER_HTML)

    return JSONResponse({"error": "Unknown docs page"}, status_code=404)


@docs_router.get("/docs", include_in_schema=False)
def docs_index_bare() -> Response:
    """Serve the landing page directly for ``/docs`` (no trailing slash).

    Registered as its own route rather than relying on a 307 redirect so
    clients that don't follow redirects still reach the index page.
    """
    return _serve_slug("index")


@docs_router.get("/docs/", include_in_schema=False)
def docs_index() -> Response:
    return _serve_slug("index")


@docs_router.get("/docs/manifest.json", include_in_schema=False)
def docs_manifest() -> Response:
    """Return the slug → title map used by the sidebar."""
    manifest_path = DOCS_BUILD_DIR / "manifest.json"
    if not manifest_path.is_file():
        return JSONResponse({})
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        logger.exception("docs manifest %s failed to parse as JSON", manifest_path)
        return JSONResponse({}, status_code=500)
    return JSONResponse(data)


@docs_router.get("/docs/{slug}", include_in_schema=False)
def docs_page(slug: str) -> Response:
    return _serve_slug(slug)
