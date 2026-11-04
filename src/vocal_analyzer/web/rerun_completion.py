"""A completed re-run replaces the session it re-analysed (ADR 0004)."""

from __future__ import annotations

import logging

from vocal_analyzer.models.edited_transcript import TranscriptConsumer
from vocal_analyzer.storage.edited_transcripts import carry_edited_transcript
from vocal_analyzer.storage.jobs import JobStore

logger = logging.getLogger(__name__)


def replace_rerun_source(
    store: JobStore, job_id: str, source_id: str, *, consumer: TranscriptConsumer | None = None
) -> None:
    """Move the source session's practice-record link and edited transcript to ``job_id``
    and delete the source.

    Runs once the re-run ``job_id`` is saved as done. A re-run that analysed with the
    edited words passes ``consumer``, which the copied transcript records as its
    ``consumed_by``. A source the user already deleted is skipped. A failure here leaves
    the re-run saved and the source in place, so it is logged and the worker carries on.
    """
    source = store.get(source_id)
    if source is None or source.status != "done" or source.label is None:
        return
    try:
        record_id = source.input.get("record_id")
        if isinstance(record_id, str):
            store.link_record(job_id, record_id)
        carry_edited_transcript(store, source_id, job_id, consumer=consumer)
        store.delete(source_id, remember=True)
    except Exception:
        logger.exception("Re-run %s could not replace its source session %s.", job_id, source_id)
