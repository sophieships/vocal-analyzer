"""The edited-transcript sidecar ``jobs/<id>/edited-transcript.json``.

The file holds one ``EditedTranscript`` (``models/edited_transcript.py``) for the saved
session whose job directory it sits in, so deleting the job removes it. It is additive under
ADR 0003: the result blob's ``schema_version`` does not change, and a job without the file has
no edited transcript.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

from vocal_analyzer.models.edited_transcript import EditedTranscript, TranscriptConsumer
from vocal_analyzer.storage.atomic import atomic_write_text
from vocal_analyzer.storage.jobs import JobStore

EDITED_TRANSCRIPT_FILENAME: Final[str] = "edited-transcript.json"


def edited_transcript_path(store: JobStore, job_id: str) -> Path:
    """Return the edited-transcript sidecar path owned by a job."""
    return store.jobs_dir / job_id / EDITED_TRANSCRIPT_FILENAME


def save_edited_transcript(store: JobStore, job_id: str, transcript: EditedTranscript) -> None:
    """Atomically write a job's sidecar; the job directory must already exist."""
    atomic_write_text(
        edited_transcript_path(store, job_id),
        json.dumps(transcript.to_dict(), allow_nan=False, indent=2, sort_keys=True),
        create_parent=False,
    )


def load_edited_transcript(store: JobStore, job_id: str) -> EditedTranscript | None:
    """Read a job's sidecar; None when it has none. Raises ``ValueError`` for a malformed one."""
    try:
        text = edited_transcript_path(store, job_id).read_text()
    except FileNotFoundError:
        return None
    return EditedTranscript.from_dict(json.loads(text))


def carry_edited_transcript(
    store: JobStore, source_id: str, job_id: str, *, consumer: TranscriptConsumer | None
) -> None:
    """Copy ``source_id``'s sidecar to ``job_id``, marked as used by ``consumer`` when given.

    Either recording may have been edited after a partial transfer. Keep the latest edit.
    """
    transcript = load_edited_transcript(store, source_id)
    if transcript is None:
        return
    current = load_edited_transcript(store, job_id)
    if current is not None and current.edited_at >= transcript.edited_at:
        return
    save_edited_transcript(
        store, job_id, transcript if consumer is None else transcript.consumed(consumer)
    )
