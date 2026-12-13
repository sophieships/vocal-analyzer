"""A completed re-run replaces the session it re-analyzed (ADR 0004)."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

from vocal_analyzer.engine.method_versions import TRANSCRIPT_EDIT_METHOD_VERSION
from vocal_analyzer.models.edited_transcript import TranscriptConsumer
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.edited_transcripts import carry_edited_transcript
from vocal_analyzer.storage.job_rows import Job, UnsupportedSchemaVersionError
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.preferences import locked_preferences
from vocal_analyzer.web import preferences
from vocal_analyzer.web.preferences_patch import move_recording_references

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
    """Known requests sort last, with job ID breaking ties independently of completion.
    Legacy requests without a date still use the last update as their finish time.
    """
    requested = job.input.get("requested_at")
    if isinstance(requested, str):
        return True, requested, job.id
    return False, job.updated_at, job.id


def replace_rerun_source(store: JobStore, job_id: str) -> None:
    """Keep the newest request in this re-run's group (ADR 0004).

    The worker or startup sweep may enter through any sibling. An older sibling can
    hold the only remaining reference and transcript if it already replaced the
    original. Transfer them before retiring it, even when retrying a partial write.
    """
    try:
        # Workers must agree on which sibling inherited the original. A concurrent
        # preferences patch must not select a retired session before its deletion.
        path = preferences.get_preferences_path()
        with restore_journal.backup_lock, locked_preferences(path):
            _finish_replacement(store, job_id, path)
    except (OSError, ValueError, sqlite3.Error, UnsupportedSchemaVersionError):
        logger.exception("Re-run %s could not replace its source session.", job_id)


def _finish_replacement(store: JobStore, job_id: str, path: Path) -> None:
    job = store.get(job_id)
    source_id = None if job is None else job.input.get("rerun_of")
    if job is None or job.status != "done" or not isinstance(source_id, str):
        return
    group = _replacement_group(store, source_id)
    if group is None:
        return
    winner, donors = group
    if any(donor.audio_path for donor in donors) and not store.resolve_audio_path(
        winner.id, winner.audio_path
    ):
        return

    retired = {donor.id for donor in donors}
    restore_journal.protect_replacement(store.root, retired, winner.id)
    # A legacy marker can predate either copy. Recover each field from the surviving
    # donors, even if a newer sibling already started inheriting it.
    for donor in donors:
        record_id = donor.input.get("record_id")
        if isinstance(record_id, str):
            store.link_record(winner.id, record_id)
        carry_edited_transcript(store, donor.id, winner.id, consumer=_consumer(winner))
    move_recording_references(path, lambda recording: recording in retired, winner.id)
    current = store.get(winner.id)
    if current is None:
        return
    if current.input.get("rerun_state") != "inherited":
        ready = store.update(winner.id, input={**current.input, "rerun_state": "inherited"})
        if ready is None:
            return
    for donor in donors:
        store.delete(donor.id, remember=True)


def _family(store: JobStore, source_id: str) -> tuple[Job, list[Job]] | None:
    """The current owner and completed requests, newest first."""
    source = store.get(source_id)
    if store.has_saved_session(source_id) != (source is not None):
        return None
    siblings = []
    for identity in store.done_reruns_of(source_id):
        sibling = store.get(identity)
        if sibling is None or identity == source_id or sibling.label is None:
            return None
        if sibling.input.get("rerun_of") != source_id or sibling.status != "done":
            return None
        siblings.append(sibling)
    siblings.sort(key=_request_order, reverse=True)
    owner = source or next((r for r in siblings if r.inherited_source), None)
    if owner is None:
        # A missing source and even a deletion receipt can result from an older
        # replacement. Neither establishes that the user canceled these requests.
        return None

    return owner, siblings


def restored_retry(store: JobStore, job: Job) -> tuple[Job, str | None]:
    """A sibling may have inherited the original edits since this retry was restored."""
    family = _family(store, job.input["rerun_of"])
    if family is None or not store.rerun_audio_matches(job, family[0]):
        return job.without_rerun(), None
    return job, family[0].id


def _replacement_group(store: JobStore, source_id: str) -> tuple[Job, list[Job]] | None:
    """Return the winning request and its donors only when ownership is known."""
    family = _family(store, source_id)
    if family is None:
        return None
    owner, siblings = family
    source = owner if owner.id == source_id else None
    eligible = []
    for sibling in siblings:
        if not store.rerun_audio_matches(sibling, owner):
            if sibling.inherited_source:
                return None
            store.update(sibling.id, input=sibling.without_rerun().input)
        elif source or sibling.inherited_source or sibling.input.get("rerun_state") == "pending":
            eligible.append(sibling)
    if not eligible:
        return None
    winner, *donors = eligible
    if source is not None:
        donors.append(source)
    return (winner, donors) if donors else None
