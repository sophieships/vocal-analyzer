"""Request guards: an allowed Host and same-origin writes always, and a shared secret.

Every HTTP request and WebSocket handshake must name an allowed host in its ``Host`` header,
or it is refused with ``400 host_not_allowed`` (a handshake closes with 1008 before it is
accepted). The allowed names are the loopback names (``localhost``, ``127.0.0.1``, ``::1``),
the address ``serve --host`` bound when it is a specific address, ``serve --allow-host`` and
the comma-separated ``VOCAL_ALLOWED_HOSTS`` variable, on any port. A page on another domain
that its owner re-resolves to ``127.0.0.1`` (DNS rebinding) sends its own name as the Host,
so this check is what stops it from reading the API; the Origin checks below cannot, because
such a page's Origin matches its Host.

The localhost server has no authentication, so its one always-on guard is about browsers:
a page on another site can send a ``multipart/form-data`` or bodyless ``POST`` to
``127.0.0.1`` without a CORS preflight. Every write under ``/api/`` (POST, PUT, PATCH,
DELETE) whose ``Origin`` header names another origin than the request's ``Host`` is refused
with ``403 cross_site_request``. The realtime WebSocket refuses a
cross-origin handshake the same way (``realtime_api.py``, close code 1008). Browsers send
``Origin`` on every such request and handshake; the CLI, tests and ``curl`` send none and pass.
Behind ``tailscale serve`` and the Vite dev proxy the ``Host`` header is the page's own, so the
app's pages pass too.

The shared secret exists for the documented ``tailscale serve`` deployment
(``docs/user/en/remote-access.md``), where the app is reachable at a known
tailnet hostname and the loopback-only bind is no longer the whole story.
Two cheap, independent defenses, both gated on the secret being configured:

- **Mutating HTTP routes** (POST/PUT/PATCH/DELETE under ``/api/``) require the
  ``X-Vocal-Auth`` header to carry the secret, compared in constant time. The
  secret authenticates non-browser callers on the tailnet. Read-only routes stay open.

- **The realtime WebSocket** requires the key in a credential subprotocol.

The secret is read from the ``VOCAL_WEB_SECRET`` environment variable rather
than ``config.toml``: it is a credential, and the deployment already installs
the server through launchd / systemd / docker where an env var is the idiomatic
secret channel (mirroring ``VOCAL_ANALYZER_ANALYSIS_WORKERS`` and
``VOCAL_PORT``). Keeping it out of the hand-written TOML also keeps it out of
the git-friendly, Time-Machine-backed config file and out of the ``/config``
API payload.
"""

from __future__ import annotations

import base64
import hmac
import ipaddress
import logging
import os
import re
from collections.abc import Awaitable, Callable, Iterable
from typing import TYPE_CHECKING, Final
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.responses import Response

from vocal_analyzer.web.errors import (
    CODE_AUTH_INVALID,
    CODE_AUTH_REQUIRED,
    CODE_CROSS_SITE_REQUEST,
    CODE_HOST_NOT_ALLOWED,
    ApiError,
    api_error_response,
)

if TYPE_CHECKING:
    from fastapi import FastAPI, Request
    from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

SHARED_SECRET_ENV_VAR: Final[str] = "VOCAL_WEB_SECRET"
AUTH_HEADER: Final[str] = "X-Vocal-Auth"
API_PATH_PREFIX: Final[str] = "/api/"
MUTATING_METHODS: Final[frozenset[str]] = frozenset({"POST", "PUT", "PATCH", "DELETE"})
ALLOWED_HOSTS_ENV_VAR: Final[str] = "VOCAL_ALLOWED_HOSTS"
_CSP_AUTHORITY = re.compile(r"[a-zA-Z0-9.-]+(?::[0-9]+)?")
_SERVED_CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self'; "
    "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "media-src 'self' blob:; font-src 'self'; object-src 'none'; "
    "base-uri 'self'; frame-ancestors 'none'; form-action 'none'"
)


def set_security_headers(request: Request, response: Response, realtime_ws_path: str) -> None:
    """Attach the installed app's CSP, Referrer-Policy, and Permissions-Policy headers."""
    if "Content-Security-Policy" not in response.headers:
        # Only insert an authority valid in a CSP host source.
        # IPv6 literals use 'self' because CSP host sources cannot express them.
        authority = request.headers.get("host", "")
        connect = "connect-src 'self'"
        if _CSP_AUTHORITY.fullmatch(authority):
            scheme = "wss" if request.scope.get("scheme") == "https" else "ws"
            connect += f" {scheme}://{authority}/api/v1{realtime_ws_path}"
        response.headers["Content-Security-Policy"] = f"{_SERVED_CSP}; {connect}"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"


PUBLISHED_HOST_ENV_VAR: Final[str] = "VOCAL_PUBLISHED_HOST"
LOOPBACK_HOST_NAMES: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})
WILDCARD_BIND_ADDRESSES: Final[frozenset[str]] = frozenset({"", "0.0.0.0", "::"})


def load_shared_secret() -> str | None:
    """Return the configured shared secret, or ``None`` when disabled.

    A missing or whitespace-only ``VOCAL_WEB_SECRET`` disables the feature so
    the localhost default stays zero-config. A present-but-whitespace value is
    almost certainly a deployment typo that would silently downgrade security,
    so it is warned about loudly rather than just ignored.
    """
    raw = os.environ.get(SHARED_SECRET_ENV_VAR, "")
    stripped = raw.strip()
    if raw and not stripped:
        logger.warning(
            "%s is set but whitespace-only — ignoring it. The shared-secret "
            "write guard is DISABLED; fix the value if you meant to enable it.",
            SHARED_SECRET_ENV_VAR,
        )
    return stripped or None


def log_guard_posture(secret: str | None) -> None:
    """Log the write-guard posture unconditionally at app construction.

    A typo'd env var silently disabling the guard is a classic silent security
    downgrade — one INFO line per startup makes the actual posture visible in
    the serve log either way.
    """
    if secret is None:
        logger.info(
            "Shared-secret write guard DISABLED (%s unset) — fine for "
            "localhost; recommended for tailnet exposure "
            "(/docs/remote-access).",
            SHARED_SECRET_ENV_VAR,
        )
    else:
        logger.info(
            "Shared-secret write guard ENABLED — mutating /api/ routes "
            "require the %s header; the realtime WebSocket is same-origin "
            "only and requires the access key.",
            AUTH_HEADER,
        )


def secret_matches(provided: str | None, expected: str) -> bool:
    """Constant-time compare a client-supplied secret against the configured one.

    ``hmac.compare_digest`` avoids leaking the secret's length or a common
    prefix through response-timing differences.
    """
    if provided is None:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


def is_mutating_api_request(method: str, path: str) -> bool:
    """Whether a request would mutate state through the JSON API.

    The guard scopes itself to writes under ``/api/`` so the static shell, the
    pre-rendered docs, and every read-only GET stay open with no secret.
    """
    return method.upper() in MUTATING_METHODS and path.startswith(API_PATH_PREFIX)


def is_same_origin(origin: str | None, host: str | None) -> bool:
    """Whether a write request or WebSocket handshake comes from the app's own origin.

    - No ``Origin`` header → allow. Non-browser clients (the CLI, tests,
      ``websockets``, ``curl``) omit it; browsers always send it on a WS handshake
      and on a POST, PUT, PATCH or DELETE, so only a first-party page reaches the
      equality branches.
    - ``Origin`` host:port equals the request ``Host`` → allow (same-origin,
      including behind ``tailscale serve`` which forwards the tailnet Host).
    - Anything else (a cross-site page, or an opaque ``"null"`` origin) → deny.
    """
    if not origin:
        return True
    origin_netloc = urlsplit(origin).netloc
    if not origin_netloc:
        return False
    return bool(host and origin_netloc == host)


def add_same_origin_write_guard(app: FastAPI) -> None:
    """Refuse API writes that a page on another origin sent (``403 cross_site_request``)."""

    @app.middleware("http")
    async def _same_origin_write_guard(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if is_mutating_api_request(request.method, request.url.path) and not is_same_origin(
            request.headers.get("origin"), request.headers.get("host")
        ):
            return api_error_response(
                ApiError(
                    code=CODE_CROSS_SITE_REQUEST,
                    message="Write requests are accepted only from this app's own pages.",
                    status=403,
                )
            )
        return await call_next(request)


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


def websocket_secret_matches(protocols: list[str], expected: str) -> bool:
    """Compare a base64url UTF-8 credential without echoing it to the client."""
    token = base64.urlsafe_b64encode(expected.encode("utf-8")).decode("ascii").rstrip("=")
    expected_protocol = "vocal-auth." + token
    return any(secret_matches(protocol, expected_protocol) for protocol in protocols)


def host_name(host: str) -> str:
    """Return the lower-case name in a ``Host`` value, without its port or trailing dot."""
    value = host.strip().lower()
    if value.startswith("["):
        return value[1:].partition("]")[0]
    if value.count(":") == 1:
        value = value.partition(":")[0]
    return value.rstrip(".")


def is_loopback_address(host: str) -> bool:
    """Whether ``serve --host`` names this machine only (``localhost`` or a loopback IP)."""
    name = host_name(host)
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def load_allowed_hosts() -> list[str]:
    """Return the names in ``VOCAL_ALLOWED_HOSTS``, split on commas and whitespace."""
    return os.environ.get(ALLOWED_HOSTS_ENV_VAR, "").replace(",", " ").split()


def served_host_names(allowed_hosts: Iterable[str], bind_host: str | None = None) -> frozenset[str]:
    """The names a request's Host may carry: loopback, the bound address, and ``allowed_hosts``."""
    names = set(LOOPBACK_HOST_NAMES)
    names.update(host_name(entry) for entry in allowed_hosts)
    if bind_host is not None and bind_host.strip() not in WILDCARD_BIND_ADDRESSES:
        names.add(host_name(bind_host))
    names.discard("")
    return frozenset(names)


class HostAllowlistMiddleware:
    """Refuse HTTP requests and WebSocket handshakes whose ``Host`` is not an allowed name."""

    def __init__(self, app: ASGIApp, allowed: frozenset[str]) -> None:
        self.app = app
        self.allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        host = Headers(scope=scope).get("host", "")
        if host_name(host) in self.allowed:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = api_error_response(
            ApiError(
                code=CODE_HOST_NOT_ALLOWED,
                message=(
                    f"This server does not answer requests for {host_name(host) or 'no host'!r}. "
                    f"Add the name to {ALLOWED_HOSTS_ENV_VAR} or pass serve --allow-host."
                ),
                status=400,
            )
        )
        await response(scope, receive, send)
