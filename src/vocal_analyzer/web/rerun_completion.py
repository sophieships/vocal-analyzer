"""A completed re-run replaces the session it re-analysed (ADR 0004)."""

from __future__ import annotations

import logging

from vocal_analyzer.engine.method_versions import TRANSCRIPT_EDIT_METHOD_VERSION
from vocal_analyzer.models.edited_transcript import TranscriptConsumer
from vocal_analyzer.storage.edited_transcripts import carry_edited_transcript
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore

logger = logging.getLogger(__name__)


def _consumer(job: Job) -> TranscriptConsumer | None:
    """The re-run as the consumer of the edited words it analysed, or None for Whisper's.

    A re-run saved before ``transcript_taken_at`` existed took its words before it finished,
    so its last update stands in for the time.
    """
    if job.input.get("transcript_source") != "edited":
        return None
    taken_at = job.input.get("transcript_taken_at")
    return TranscriptConsumer(
        TRANSCRIPT_EDIT_METHOD_VERSION, job.id, taken_at if isinstance(taken_at, str)
        else job.updated_at,
    )


def replace_rerun_source(store: JobStore, job_id: str) -> None:
    """Move the source session's practice-record link and edited transcript to the re-run
    ``job_id`` and delete the source.

    Runs once the re-run is saved as done, from the worker and from the boot sweep
    ``finish_rerun_replacements``. A re-run that analysed with the edited words is recorded
    as the copied transcript's ``consumed_by``. A source the user already deleted is skipped.
    Each step is skipped when already done, so a run cut short is finished by running it
    again. A failure leaves the re-run saved and the source in place for the next boot, so it
    is logged and the caller carries on.
    """
    job = store.get(job_id)
    source_id = None if job is None else job.input.get("rerun_of")
    if job is None or not isinstance(source_id, str):
        return
    source = store.get(source_id)
    if source is None or source.status != "done" or source.label is None:
        return
    try:
        record_id = source.input.get("record_id")
        if isinstance(record_id, str):
            store.link_record(job_id, record_id)
        carry_edited_transcript(store, source_id, job_id, consumer=_consumer(job))
        store.delete(source_id, remember=True)
    except Exception:
        logger.exception("Re-run %s could not replace its source session %s.", job_id, source_id)
