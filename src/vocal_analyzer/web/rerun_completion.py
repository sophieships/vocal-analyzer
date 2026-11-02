"""A completed re-run replaces the session it re-analysed (ADR 0004)."""

from __future__ import annotations

import logging

from vocal_analyzer.storage.jobs import JobStore

logger = logging.getLogger(__name__)


def replace_rerun_source(store: JobStore, job_id: str, source_id: str) -> None:
    """Move the source session's practice-record link to ``job_id`` and delete the source.

    Runs once the re-run ``job_id`` is saved as done. A source the user already
    deleted is skipped. A failure here leaves the re-run saved and the source in
    place, so it is logged and the worker carries on.
    """
    source = store.get(source_id)
    if source is None or source.status != "done" or source.label is None:
        return
    try:
        record_id = source.input.get("record_id")
        if isinstance(record_id, str):
            store.link_record(job_id, record_id)
        store.delete(source_id, remember=True)
    except Exception:
        logger.exception("Re-run %s could not replace its source session %s.", job_id, source_id)
