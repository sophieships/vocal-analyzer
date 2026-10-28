"""The job index's kinds and statuses, and the rows read off the index without a blob read."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

JobKind = Literal["analyze"]
# "held": the audio is finalized and durable but analysis is deliberately not
# submitted — a realtime take waiting on the user's Save/Discard decision.
# Abandoned holds are DELETED (job + WAV) by the watchdog sweep and the
# startup reconcile — erroring them would strand audio no API path can
# remove. Save responds with 404 after that, and the client degrades to a
# summary-only record.
JobStatus = Literal["queued", "held", "transcribing", "analyzing", "done", "error"]


@dataclass(frozen=True)
class ActiveJobRow:
    """A non-terminal job's index row: id/status/updated_at, no blob read.

    The watchdog sweep needs exactly these three scalars to decide whether a
    heartbeat is stale; reading the full job.json + result.json per row (as
    ``list`` does via ``get``) is what made the sweep an O(N) blob scan on the
    event loop. :meth:`JobStore.list_active` returns these straight off the
    covering index instead.
    """

    id: str
    status: JobStatus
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
