"""FastAPI router for the pre-built user guide and the API docs.

The guide's Markdown renders offline via ``scripts/build_docs.py`` (wired
into ``make docs``). The guide routes serve the packaged HTML from
``web/docs/en/``, so ``mistune`` is only needed in the ``docs`` dependency
group. FastAPI renders Swagger UI; this module renders the ReDoc page.
"""

from __future__ import annotations

import json
import logging
from html import escape
from importlib.resources import files

from fastapi import APIRouter, Request
from fastapi.openapi.docs import get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse, JSONResponse, Response

logger = logging.getLogger(__name__)

DOCS_BUILD_DIR = files("vocal_analyzer").joinpath("web", "docs", "en")

_SLUG_ALLOWED = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
_DOCS_CSP_BASE = (
    "default-src 'none'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'none'; object-src 'none'; "
    "base-uri 'self'; form-action 'none'"
)
_SWAGGER_CSP = (
    _DOCS_CSP_BASE + "; script-src 'unsafe-inline' https://cdn.jsdelivr.net; "
    "style-src 'unsafe-inline' https://cdn.jsdelivr.net"
)
_REDOC_CSP = _DOCS_CSP_BASE + "; script-src 'self'; style-src 'unsafe-inline'; font-src data:"
_OAUTH_REDIRECT_PATH = "/api/docs/oauth2-redirect"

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
    if slug == "index" and not DOCS_BUILD_DIR.is_dir():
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


async def swagger(request: Request) -> HTMLResponse:
    root = request.scope.get("root_path", "").rstrip("/")
    response = get_swagger_ui_html(
        openapi_url=root + request.app.openapi_url,
        title=f"{request.app.title} - Swagger UI",
        oauth2_redirect_url=root + _OAUTH_REDIRECT_PATH,
        swagger_favicon_url=f"{root}/favicon.svg",
        swagger_ui_parameters={"validatorUrl": None},
    )
    response.headers["Content-Security-Policy"] = _SWAGGER_CSP
    return response


async def redoc(request: Request) -> HTMLResponse:
    root = escape(request.scope.get("root_path", "").rstrip("/"))
    # The ReDoc bundle is an ES module that starts itself on the <redoc> element and reads its
    # options from the element's attributes. Without disable-telemetry it reports usage to Redocly.
    page = (
        "<!DOCTYPE html>\n"
        '<html lang="en"><head><meta charset="utf-8">'
        f"<title>{escape(request.app.title)} - ReDoc</title>"
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<link rel="icon" href="{root}/favicon.svg">'
        "<style>body { margin: 0; padding: 0; }</style></head><body>"
        "<noscript>ReDoc needs JavaScript to show the API documentation.</noscript>"
        f'<redoc spec-url="{root}{escape(request.app.openapi_url)}" disable-telemetry="true">'
        "</redoc>"
        f'<script type="module" src="{root}/api-docs/redoc.standalone.js"></script>'
        "</body></html>\n"
    )
    return HTMLResponse(page, headers={"Content-Security-Policy": _REDOC_CSP})


async def swagger_oauth_redirect(_request: Request) -> HTMLResponse:
    response = get_swagger_ui_oauth2_redirect_html()
    response.headers["Content-Security-Policy"] = _SWAGGER_CSP
    return response


docs_router.add_route("/api/docs", swagger, methods=["GET"], include_in_schema=False)
docs_router.add_route("/api/redoc", redoc, methods=["GET"], include_in_schema=False)
docs_router.add_route(
    _OAUTH_REDIRECT_PATH, swagger_oauth_redirect, methods=["GET"], include_in_schema=False
)
