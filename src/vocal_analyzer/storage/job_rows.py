"""The persisted job model and its schema errors, the job index's kinds and
statuses, and the rows read off the index without a blob read."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

JobKind = Literal["analyze"]
# "held": the audio is finalized and durable but analysis is deliberately not
# submitted — a realtime take waiting on the user's Save/Discard decision.
# Abandoned holds are DELETED (job + WAV) by the watchdog sweep and the
# startup reconcile — erroring them would strand audio no API path can
# remove. Save responds with 404 after that, and the client degrades to a
# summary-only record.
JobStatus = Literal["queued", "held", "transcribing", "analyzing", "done", "error"]


SCHEMA_VERSION = "2"


class UnsupportedSchemaVersionError(Exception):
    """A persisted job carries a schema_version this code cannot read."""

    def __init__(self, found: str, expected: str) -> None:
        super().__init__(
            f"Unsupported schema_version {found!r}; this build understands {expected!r}",
        )
        self.found = found
        self.expected = expected


class JobReadError(OSError):
    """A persisted job blob exists but cannot be read as a valid job."""

    def __init__(self, job_id: str, path: Path, message: str) -> None:
        super().__init__(f"Failed to read job {job_id!r} from {path}: {message}")
        self.job_id = job_id
        self.path = path


@dataclass(frozen=True)
class Job:
    id: str
    kind: JobKind
    status: JobStatus
    phase: str
    message: str | None
    created_at: str
    updated_at: str
    input: dict[str, Any]
    result: dict[str, Any] | None = None
    result_path: str | None = None
    error: dict[str, Any] | None = None
    audio_path: str | None = None
    label: str | None = None
    filename: str | None = None
    attempt: int = 0
    #: ``{"code", "message"}`` when a completed analysis could not save its
    #: speaker vector; the vector is recomputed on the next similarity read.
    speaker_vector_error: dict[str, Any] | None = None
    schema_version: str = SCHEMA_VERSION

    @classmethod
    def new(
        cls,
        *,
        id: str | None = None,
        kind: JobKind = "analyze",
        input: dict[str, Any] | None = None,
        audio_path: str | None = None,
        filename: str | None = None,
        label: str | None = None,
    ) -> Job:
        now = datetime.now(UTC).isoformat()
        return cls(
            id=id or uuid.uuid4().hex,
            kind=kind,
            status="queued",
            phase="queued",
            message="Queued for analysis",
            created_at=now,
            updated_at=now,
            input=input or {},
            audio_path=audio_path,
            filename=filename,
            label=label,
        )

    def with_updates(self, **fields: Any) -> Job:
        fields.setdefault("updated_at", datetime.now(UTC).isoformat())
        return replace(self, **fields)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "id": self.id,
            "attempt": self.attempt,
            "kind": self.kind,
            "status": self.status,
            "phase": self.phase,
            "message": self.message,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "input": self.input,
            "result_path": self.result_path,
            "error": self.error,
            "audio_path": self.audio_path,
            "label": self.label,
            "filename": self.filename,
            "speaker_vector_error": self.speaker_vector_error,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Job:
        found = data.get("schema_version")
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=str(found),
                expected=SCHEMA_VERSION,
            )
        return cls(
            id=str(data["id"]),
            attempt=int(data.get("attempt", 0)),
            kind=data["kind"],
            status=data["status"],
            phase=str(data.get("phase") or data["status"]),
            message=data.get("message"),
            created_at=str(data["created_at"]),
            updated_at=str(data["updated_at"]),
            input=dict(data.get("input") or {}),
            result=None,
            result_path=data.get("result_path"),
            error=data.get("error"),
            audio_path=data.get("audio_path"),
            label=data.get("label"),
            filename=data.get("filename"),
            speaker_vector_error=data.get("speaker_vector_error"),
            schema_version=str(found),
        )



@dataclass(frozen=True)
class ActiveJobRow:
    """A job's index row: id/status/attempt/updated_at, no blob read.

    The watchdog sweep needs these scalars to decide whether a job is stale and
    to guard its flip on the row it read; reading the full job.json + result.json per row (as
    ``list`` does via ``get``) is what made the sweep an O(N) blob scan on the
    event loop. :meth:`JobStore.list_active` returns these straight off the
    covering index instead.
    """

    id: str
    status: JobStatus
    attempt: int
    updated_at: str


@dataclass(frozen=True)
class SessionHeadline:
    """A saved session's listing row: metadata + denormalized headline scalars.

    ``headlines`` maps :data:`SESSION_HEADLINE_KEYS` keys to their values,
    omitting any that are absent, in the same order the web listing emits them.
    Only :meth:`JobStore._headline_from_row` constructs instances, which is what
    keeps that key-set/ordering contract honest.
    """

    id: str
    label: str | None
    created_at: str
    filename: str | None
    audio_path: str | None
    headlines: dict[str, float]
    duration_seconds: float | None
    analysis_method_version: str | dict[str, str] = "1"
    # False for an entry saved without an analysis (its result is null).
    has_analysis: bool = True
