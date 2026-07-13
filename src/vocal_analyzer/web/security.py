"""Optional shared-secret hardening for remote (tailscale) exposure.

Localhost runs zero-config: with the secret unset (the default) nothing here
changes behaviour. It exists for the documented ``tailscale serve`` deployment
(``docs/deploy/remote-access.md``), where the app is reachable at a known
tailnet hostname and the loopback-only bind is no longer the whole story.

Two cheap, independent defences, both gated on the secret being configured:

- **Mutating HTTP routes** (POST/PUT/PATCH/DELETE under ``/api/``) require the
  ``X-Vocal-Auth`` header to carry the secret, compared in constant time. This
  closes the CSRF hole called out in the review: ``multipart/form-data`` is a
  CORS-*simple* content type, so a malicious page could otherwise fire a
  no-preflight ``POST /api/v1/jobs`` at the tailnet host. Requiring a custom
  header forces a CORS preflight the app never satisfies, and the secret
  authenticates non-browser callers on the tailnet. Read-only routes stay open.

- **The realtime WebSocket** enforces a same-origin check (see
  ``is_same_origin_websocket``) — browsers cannot attach custom headers to a
  ``WebSocket`` handshake, so the header guard cannot cover it; an origin
  allowlist blocks cross-site WebSocket hijacking instead.

The secret is read from the ``VOCAL_WEB_SECRET`` environment variable rather
than ``config.toml``: it is a credential, and the deployment already installs
the server through launchd / systemd / docker where an env var is the idiomatic
secret channel (mirroring ``VOCAL_ANALYZER_ANALYSIS_WORKERS`` and
``VOCAL_PORT``). Keeping it out of the hand-written TOML also keeps it out of
the git-friendly, Time-Machine-backed config file and out of the ``/config``
API payload.
"""

from __future__ import annotations

import hmac
import logging
import os
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Final
from urllib.parse import urlsplit

from starlette.responses import Response

from vocal_analyzer.web.errors import (
    CODE_AUTH_INVALID,
    CODE_AUTH_REQUIRED,
    ApiError,
    api_error_response,
)

if TYPE_CHECKING:
    from fastapi import FastAPI, Request

logger = logging.getLogger(__name__)

SHARED_SECRET_ENV_VAR: Final[str] = "VOCAL_WEB_SECRET"
AUTH_HEADER: Final[str] = "X-Vocal-Auth"
API_PATH_PREFIX: Final[str] = "/api/"
MUTATING_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def load_shared_secret() -> str | None:
    """Return the configured shared secret, or ``None`` when disabled.

    A missing or whitespace-only ``VOCAL_WEB_SECRET`` disables the feature so
    the localhost default stays zero-config.
    """
    raw = os.environ.get(SHARED_SECRET_ENV_VAR, "").strip()
    return raw or None


def secret_matches(provided: str | None, expected: str) -> bool:
    """Constant-time compare a client-supplied secret against the configured one.

    ``hmac.compare_digest`` avoids leaking the secret's length or a common
    prefix through response-timing differences.
    """
    if provided is None:
        return False
    return hmac.compare_digest(provided, expected)


def is_mutating_api_request(method: str, path: str) -> bool:
    """Whether a request would mutate state through the JSON API.

    The guard scopes itself to writes under ``/api/`` so the static shell, the
    pre-rendered docs, and every read-only GET stay open with no secret.
    """
    return method.upper() in MUTATING_METHODS and path.startswith(API_PATH_PREFIX)


def is_same_origin_websocket(origin: str | None, host: str | None) -> bool:
    """Whether a WebSocket handshake may proceed under the origin allowlist.

    - No ``Origin`` header → allow. Non-browser clients (the CLI, tests,
      ``websockets``) omit it; browsers always send it on a WS handshake, so
      only a first-party page reaches the ``origin == host`` branch.
    - ``Origin`` host:port equals the request ``Host`` → allow (same-origin,
      including behind ``tailscale serve`` which forwards the tailnet Host).
    - Anything else (a cross-site page, or an opaque ``"null"`` origin) → deny.
    """
    if not origin:
        return True
    if not host:
        return False
    return urlsplit(origin).netloc == host


def add_shared_secret_middleware(app: FastAPI, secret: str) -> None:
    """Require ``X-Vocal-Auth`` on mutating API routes when a secret is set.

    Installed only when a secret is configured, so the default localhost app
    carries no extra request-path work. Rejections use the same structured
    error envelope as the rest of the API (``code`` / ``message`` / ``error``):
    ``401 auth_required`` for a missing header, ``403 auth_invalid`` for a wrong
    one.
    """

    @app.middleware("http")
    async def _shared_secret_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if is_mutating_api_request(request.method, request.url.path):
            provided = request.headers.get(AUTH_HEADER)
            if provided is None:
                return api_error_response(
                    ApiError(
                        code=CODE_AUTH_REQUIRED,
                        message=(
                            "This server requires the access key on write requests. "
                            f"Send it in the {AUTH_HEADER} header."
                        ),
                        status=401,
                    )
                )
            if not secret_matches(provided, secret):
                return api_error_response(
                    ApiError(
                        code=CODE_AUTH_INVALID,
                        message="Invalid access key.",
                        status=403,
                    )
                )
        return await call_next(request)
