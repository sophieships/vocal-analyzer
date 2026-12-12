"""A completed re-run replaces the session it re-analyzed (ADR 0004)."""

from __future__ import annotations

import logging

from vocal_analyzer.engine.method_versions import TRANSCRIPT_EDIT_METHOD_VERSION
from vocal_analyzer.models.edited_transcript import TranscriptConsumer
from vocal_analyzer.storage.edited_transcripts import carry_edited_transcript
from vocal_analyzer.storage.job_rows import Job
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.preferences_patch import replace_recording_references

logger = logging.getLogger(__name__)


def _consumer(job: Job) -> TranscriptConsumer | None:
    """The re-run as the consumer of the edited words it analyzed, or None for Whisper's.

    A re-run saved before ``transcript_taken_at`` existed took its words before it finished,
    so its last update stands in for the time.
    """
    if job.input.get("transcript_source") != "edited":
        return None
    taken_at = job.input.get("transcript_taken_at")
    return TranscriptConsumer(
        TRANSCRIPT_EDIT_METHOD_VERSION,
        job.id,
        taken_at if isinstance(taken_at, str) else job.updated_at,
    )


def _request_order(job: Job) -> tuple[bool, str, str]:
    """Sorts re-runs by when they were requested. A re-run saved before ``requested_at``
    existed counts as older than any that has it, and between two such re-runs the later
    finisher, by last update, counts as newer."""
    requested = job.input.get("requested_at")
    if isinstance(requested, str):
        return True, requested, job.updated_at
    return False, "", job.updated_at


def replace_rerun_source(store: JobStore, job_id: str) -> None:
    """Leave the recording that re-run ``job_id`` re-analyzed with one session: the newest
    re-run request's (ADR 0004).

    Runs once the re-run is saved as done, from the worker and from the boot sweep
    ``finish_rerun_replacements``. With S the session the re-run was made from:

    1. a done re-run of S requested later exists: this re-run is deleted;
    2. S is saved: this re-run replaces it;
    3. S is gone and done re-runs of S requested earlier exist: this re-run replaces them;
    4. nothing of S is left, so the person deleted the recording: this re-run is deleted.

    Replacing moves the practice-record link and edited transcript of the newest session
    replaced to this re-run and deletes every session replaced. A re-run that analyzed with
    the edited words is recorded as the copied transcript's ``consumed_by``. The re-run is
    marked ``replaced_source`` first, so running this again finishes a replacement cut short
    and never deletes the session that won. A deletion is remembered the way the person's
    own delete is. A failure is logged and the caller carries on.
    """
    job = store.get(job_id)
    source_id = None if job is None else job.input.get("rerun_of")
    if job is None or job.status != "done" or not isinstance(source_id, str):
        return
    try:
        siblings = [
            sibling
            for other in store.done_reruns_of(source_id)
            if other != job_id and (sibling := store.get(other)) is not None
        ]
        if any(_request_order(sibling) > _request_order(job) for sibling in siblings):
            store.delete(job_id, remember=True)
            return
        source = store.get(source_id)
        if source is not None and source.status == "done" and source.label is not None:
            replaced = [source]
        elif siblings:
            replaced = sorted(siblings, key=_request_order)
        elif job.input.get("replaced_source") is True:
            return
        else:
            store.delete(job_id, remember=True)
            return
        store.update(job_id, input={**job.input, "replaced_source": True})
        heir = replaced[-1]
        record_id = heir.input.get("record_id")
        if isinstance(record_id, str):
            store.link_record(job_id, record_id)
        carry_edited_transcript(store, heir.id, job_id, consumer=_consumer(job))
        for session in replaced:
            if store.delete(session.id, remember=True):
                replace_recording_references(session.id, job_id)
    except Exception:
        logger.exception("Re-run %s could not replace its source session %s.", job_id, source_id)
