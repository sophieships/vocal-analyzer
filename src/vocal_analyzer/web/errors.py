"""Structured error envelope for HTTP API responses.

Route code raises ``RaisedApiError(ApiError(...))``. The application-level
handler renders every structured 4xx/5xx through ``api_error_response`` with
this fixed shape:

    {
      "code":    "validation_failed",   // stable machine-readable slug
      "message": "Human-readable text", // safe to show users verbatim
      "error":   "Human-readable text", // legacy alias of `message`
      "details": { ... }                // optional, error-code-specific
    }

The ``error`` field duplicates ``message`` for clients that read
``data.error``. It can be removed once no live dashboard reads it.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from fastapi.responses import JSONResponse
from pydantic import BaseModel

_PYDANTIC_VALUE_ERROR_PREFIX = "Value error, "


def format_pydantic_message(
    errors: Sequence[Mapping[str, Any]],
) -> str:
    """Render a Pydantic error list as a one-line human-readable message.

    Shared by the FastAPI exception handler in ``web.app`` and the routes
    that validate by hand (``jobs_api``, ``realtime_api``) so they
    produce the same wire text. Strips the ``"Value error, "``
    prefix Pydantic emits for custom-validator failures.
    """
    parts: list[str] = []
    for err in errors:
        loc_parts = [str(p) for p in err.get("loc", ()) if p not in ("__root__", "body")]
        loc = ".".join(loc_parts)
        msg = err.get("msg", "invalid")
        if err.get("type") == "value_error" and msg.startswith(
            _PYDANTIC_VALUE_ERROR_PREFIX,
        ):
            msg = msg[len(_PYDANTIC_VALUE_ERROR_PREFIX) :]
        parts.append(f"{loc}: {msg}" if loc else msg)
    return "; ".join(parts)


def scrub_pydantic_errors(
    errors: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Strip non-JSON-serializable fields from a Pydantic error list.

    ``ValidationError.errors()`` includes the original ``ValueError``
    instance under ``ctx.error`` for custom-validator failures.
    JSONResponse cannot serialize that — leaving it in ``details``
    crashes the exception handler with an opaque 500. Returns a list
    of dicts where every value is JSON-safe.
    """
    out: list[dict[str, Any]] = []
    for err in errors:
        scrubbed: dict[str, Any] = {k: _json_safe(v) for k, v in err.items() if k != "ctx"}
        ctx = err.get("ctx")
        if isinstance(ctx, dict):
            scrubbed["ctx"] = {
                k: str(v) if isinstance(v, BaseException) else _json_safe(v) for k, v in ctx.items()
            }
        out.append(scrubbed)
    return out


def _json_safe(value: Any) -> Any:
    """Replace non-finite error inputs with text, including nested inputs."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, Mapping):
        return {k: _json_safe(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(v) for v in value]
    return value


class ApiErrorEnvelope(BaseModel):
    """Wire schema shared by explicit and framework-generated API errors."""

    code: str
    message: str
    error: str
    details: dict[str, Any] | None = None


WRITE_GUARD_RESPONSES: dict[int | str, dict[str, Any]] = {
    401: {"model": ApiErrorEnvelope},
    403: {"model": ApiErrorEnvelope},
}

TOO_LARGE_RESPONSES: dict[int | str, dict[str, Any]] = {
    413: {"model": ApiErrorEnvelope, "description": "Request Entity Too Large"},
}


@dataclass(frozen=True)
class ApiError:
    """Structured error payload for API responses.

    ``code`` is a stable machine-readable slug; ``message`` is the
    human-readable text. The wire envelope is built by
    :py:func:`to_payload`.
    """

    code: str
    message: str
    status: int
    details: dict[str, Any] | None = None

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
            # Duplicated for clients that read ``data.error``.
            "error": self.message,
        }
        if self.details is not None:
            payload["details"] = self.details
        return payload


def api_error_response(err: ApiError) -> JSONResponse:
    """Render an ApiError as a FastAPI JSONResponse."""
    return JSONResponse(err.to_payload(), status_code=err.status)


class RaisedApiError(Exception):
    """A structured API failure raised by routes, helpers, and dependencies.

    Raising is the single error pattern throughout the HTTP API, so callers do
    not thread a ``JSONResponse``-or-value union through route logic. The
    application registers a handler (``web.app``) that renders ``error``
    through ``api_error_response`` with the stable wire envelope above.
    """

    def __init__(self, error: ApiError) -> None:
        super().__init__(error.message)
        self.error = error


# ── Stable error-code constants ───────────────────────────────────────

# 4xx
CODE_ROUTE_NOT_FOUND = "route_not_found"
CODE_METHOD_NOT_ALLOWED = "method_not_allowed"
CODE_HTTP_ERROR = "http_error"
CODE_NO_FILE_PROVIDED = "no_file_provided"
CODE_VALIDATION_FAILED = "validation_failed"
CODE_UPLOAD_TOO_LARGE = "upload_too_large"
CODE_JOB_NOT_FOUND = "job_not_found"
CODE_JOB_NOT_COMPLETE = "job_not_complete"
CODE_JOB_NOT_HELD = "job_not_held"
CODE_AUDIO_NOT_FOUND = "audio_not_found"
CODE_SESSION_NOT_FOUND = "session_not_found"
CODE_PRACTICE_RECORD_NOT_FOUND = "practice_record_not_found"
CODE_RUN_NOT_FOUND = "run_not_found"
CODE_UNKNOWN_METRIC = "unknown_metric"
CODE_REFERENCE_EXISTS = "reference_exists"
CODE_REFERENCE_NOT_FOUND = "reference_not_found"
CODE_INVALID_NAME = "invalid_name"
CODE_EMBEDDING_MODEL_MISMATCH = "embedding_model_mismatch"
CODE_CONFIG_VALIDATION = "config_validation"
CODE_PREFERENCES_VALIDATION = "preferences_validation"
CODE_PREFERENCES_CONFLICT = "preferences_conflict"
CODE_PRACTICE_RECORD_CONFLICT = "practice_record_conflict"
CODE_PRACTICE_RECORD_DELETED = "practice_record_deleted"
CODE_ARCHIVE_INVALID = "archive_invalid"
CODE_BACKUP_BUSY = "backup_busy"
CODE_ARCHIVE_DUPLICATE = "archive_duplicate"
CODE_RESTORE_UNDO_UNAVAILABLE = "restore_undo_unavailable"
# Remote-exposure hardening (opt-in shared secret; see web.security).
CODE_AUTH_REQUIRED = "auth_required"
CODE_AUTH_INVALID = "auth_invalid"
# Always on: an API write from another origin's page (see web.security).
CODE_CROSS_SITE_REQUEST = "cross_site_request"
# Always on: a request whose Host is not one of the app's own names (see web.security).
CODE_HOST_NOT_ALLOWED = "host_not_allowed"

# 5xx
CODE_INTERNAL_ERROR = "internal_error"
CODE_AUDIO_SAVE_FAILED = "audio_save_failed"
CODE_PRACTICE_SAVE_FAILED = "practice_save_failed"
CODE_PRACTICE_DELETE_FAILED = "practice_delete_failed"
CODE_PRACTICE_HISTORY_UNREADABLE = "practice_history_unreadable"
CODE_PREFERENCES_SAVE_FAILED = "preferences_save_failed"
CODE_JOB_READ_FAILED = "job_read_failed"
CODE_SESSION_READ_FAILED = "session_read_failed"
CODE_SPEAKER_VECTOR_SAVE_FAILED = "speaker_vector_save_failed"
CODE_SESSION_DELETE_FAILED = "session_delete_failed"
CODE_SCHEMA_UNSUPPORTED = "schema_unsupported"
CODE_BENCHMARK_HISTORY_UNREADABLE = "benchmark_history_unreadable"
CODE_BENCHMARK_RUN_CORRUPT = "benchmark_run_corrupt"
CODE_NEURAL_UNAVAILABLE = "neural_unavailable"
CODE_BACKUP_EXPORT_FAILED = "backup_export_failed"
CODE_BACKUP_RESTORE_FAILED = "backup_restore_failed"

API_ERROR_CODES = frozenset(value for name, value in globals().items() if name.startswith("CODE_"))
