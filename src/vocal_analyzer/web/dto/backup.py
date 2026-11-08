"""DTOs for backup restore and its undo (``web/backup_api.py``)."""

from __future__ import annotations

from vocal_analyzer.web.dto._base import BaseDTO


class RestoreCounts(BaseDTO):
    sessions: int
    unfinished_analyses: int
    practice_records: int
    speaker_references: int


class RestoreSummaryView(BaseDTO):
    """What a restore adds, skips as already here, and replaces. With ``dry_run`` nothing
    was changed; the Confirm sheet shows this before the restore."""

    dry_run: bool
    backup_version: int
    added: RestoreCounts
    skipped: RestoreCounts
    #: ``preferences.<section>`` and ``settings.<name>`` entries whose value changes.
    replaced: tuple[str, ...]


class RemovedCounts(BaseDTO):
    recordings: int
    practice_records: int
    speaker_references: int


class RestoreUndoView(BaseDTO):
    """What undo removed. Preferences and settings are back to their values before the
    restore, except each preference section or setting changed since the restore, which is
    kept."""

    removed: RemovedCounts
    #: The names from the restore's ``replaced`` that changed after the restore and were kept.
    kept: tuple[str, ...]
