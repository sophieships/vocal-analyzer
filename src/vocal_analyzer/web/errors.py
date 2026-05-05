"""Structured error envelope for HTTP API responses.

Every 4xx/5xx the API returns goes through ``api_error_response`` and
carries a fixed shape:

    {
      "code":    "validation_failed",   // stable machine-readable slug
      "message": "Human-readable text", // safe to show users verbatim
      "error":   "Human-readable text", // legacy alias of `message`
      "details": { ... }                // optional, error-code-specific
    }

The ``error`` field duplicates ``message`` for backwards compatibility
with pre-v1 dashboards that read ``data.error``. It is scheduled for
removal in Phase 6 of the v1 API plan, after one minor release in
which the dashboard reads ``message`` first.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi.responses import JSONResponse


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
            # Legacy alias — see module docstring.
            "error": self.message,
        }
        if self.details is not None:
            payload["details"] = self.details
        return payload


def api_error_response(err: ApiError) -> JSONResponse:
    """Render an ApiError as a FastAPI JSONResponse."""
    return JSONResponse(err.to_payload(), status_code=err.status)


# ── Stable error-code constants ───────────────────────────────────────
# Keep this list small and meaningful. New routes should reuse an
# existing code where the meaning matches; only add a new constant when
# clients genuinely need to distinguish the failure mode.

# 4xx
CODE_NO_FILE_PROVIDED = "no_file_provided"
CODE_VALIDATION_FAILED = "validation_failed"
CODE_UPLOAD_TOO_LARGE = "upload_too_large"
CODE_JOB_NOT_FOUND = "job_not_found"
CODE_JOB_NOT_COMPLETE = "job_not_complete"
CODE_AUDIO_NOT_FOUND = "audio_not_found"
CODE_SESSION_NOT_FOUND = "session_not_found"
CODE_RUN_NOT_FOUND = "run_not_found"
CODE_UNKNOWN_METRIC = "unknown_metric"

# 5xx
CODE_AUDIO_SAVE_FAILED = "audio_save_failed"
CODE_SESSION_READ_FAILED = "session_read_failed"
CODE_SESSION_DELETE_FAILED = "session_delete_failed"
CODE_SCHEMA_UNSUPPORTED = "schema_unsupported"
CODE_BENCHMARK_HISTORY_UNREADABLE = "benchmark_history_unreadable"
CODE_BENCHMARK_RUN_CORRUPT = "benchmark_run_corrupt"
