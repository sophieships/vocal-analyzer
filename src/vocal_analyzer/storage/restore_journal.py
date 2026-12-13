"""The last backup restore, recorded so it can be undone (docs/design/redesign/SETTINGS.md).

``last-restore.json`` in the data root lists what the restore added, and the names it
replaces (``preferences.<section>`` and ``settings.<name>``) with the preferences document
and the scalar settings as they were before the restore and as the restore writes them. All
of it is known from the plan, so the journal is written whole with status ``applying``
before the first change, and turns ``applied`` after the last. Undo compares each replaced
name with the value the restore wrote: it puts back one that still has that value and keeps
one changed since. That holds for an ``applying`` journal too, whatever part of the restore
ran. A new restore replaces the journal; undoing removes it.

The ``applied`` journal records ``applied_at``. Undo is refused once ``RESTORE_UNDO_WINDOW_S``
have passed since then, which covers the 8 s undo bar and a slow request; a journal without
``applied_at`` was written before the window existed and counts as expired.

A journal without ``version`` comes from an older build and held each settings file's text.
It is read only to be removed: an ``applied`` one counts as expired, and an ``applying`` one
is undone by writing each file's text back (``legacy_files``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from vocal_analyzer.storage.atomic import atomic_write_text

JOURNAL_NAME = "last-restore.json"
JournalStatus = Literal["applying", "applied"]
JOURNAL_VERSION = 2
RESTORE_UNDO_WINDOW_S = 60
# Held throughout export, restore and Undo. A replacement takes it before the
# preferences lock so Undo cannot act on a stale list of imported recordings.
backup_lock = Lock()


def clock() -> datetime:
    """The time the undo window is measured by; tests replace it."""
    return datetime.now(UTC)


@dataclass(frozen=True)
class RestoreJournal:
    status: JournalStatus
    created_at: str
    jobs: tuple[str, ...]
    practice_records: tuple[str, ...]
    #: (name, created_at) of each speaker reference the restore wrote.
    references: tuple[tuple[str, str], ...]
    #: ``preferences.<section>`` and ``settings.<name>`` for each value the restore replaces.
    replaced: tuple[str, ...]
    #: The preferences document before the restore and as the restore writes it.
    preferences_before: dict[str, Any]
    preferences_after: dict[str, Any]
    #: Whether ``config.toml`` existed before the restore.
    config_stored: bool
    #: Every ``UserConfig`` field before the restore and as the restore writes it.
    config_before: dict[str, Any]
    config_after: dict[str, Any]
    #: When the restore turned ``applied``; ``None`` while ``applying``.
    applied_at: str | None = None
    #: An older build's ``applying`` journal: (path, text before the restore or ``None``) of
    #: each settings file. Empty for a journal this build wrote.
    legacy_files: tuple[tuple[str, str | None], ...] = ()

    def undo_expired(self, now: datetime) -> bool:
        """Whether an ``applied`` restore is past its undo window at ``now``."""
        if self.status != "applied":
            return False
        if self.applied_at is None:
            return True
        elapsed = now - datetime.fromisoformat(self.applied_at)
        return elapsed > timedelta(seconds=RESTORE_UNDO_WINDOW_S)

    def to_dict(self) -> dict[str, object]:
        return {
            "version": JOURNAL_VERSION,
            "status": self.status,
            "created_at": self.created_at,
            "applied_at": self.applied_at,
            "jobs": list(self.jobs),
            "practice_records": list(self.practice_records),
            "references": [list(item) for item in self.references],
            "replaced": list(self.replaced),
            "preferences": {"before": self.preferences_before, "after": self.preferences_after},
            "config": {
                "stored": self.config_stored,
                "before": self.config_before,
                "after": self.config_after,
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RestoreJournal:
        status = data["status"]
        if status not in ("applying", "applied"):
            raise ValueError(f"restore journal status {status!r} is unknown")
        added: dict[str, Any] = {
            "status": status,
            "created_at": str(data["created_at"]),
            "jobs": tuple(str(item) for item in data["jobs"]),
            "practice_records": tuple(str(item) for item in data["practice_records"]),
            "references": tuple((str(name), str(created)) for name, created in data["references"]),
        }
        if "version" not in data:
            return cls._from_legacy(data, **added)
        if data["version"] != JOURNAL_VERSION:
            raise ValueError(f"restore journal version {data['version']!r} is unknown")
        preferences, config = data["preferences"], data["config"]
        return cls(
            **added,
            applied_at=None if data.get("applied_at") is None else str(data["applied_at"]),
            replaced=tuple(str(item) for item in data["replaced"]),
            preferences_before=dict(preferences["before"]),
            preferences_after=dict(preferences["after"]),
            config_stored=bool(config["stored"]),
            config_before=dict(config["before"]),
            config_after=dict(config["after"]),
        )

    @classmethod
    def _from_legacy(cls, data: dict[str, Any], **added: Any) -> RestoreJournal:
        """An older build's journal; ``applied_at`` is dropped, so an applied one is expired."""
        files = () if added["status"] == "applied" else data["files"]
        return cls(
            **added,
            replaced=(),
            preferences_before={},
            preferences_after={},
            config_stored=True,
            config_before={},
            config_after={},
            legacy_files=tuple((str(item["path"]), item["text"]) for item in files),
        )


def journal_path(data_root: Path) -> Path:
    return data_root / JOURNAL_NAME


def put_back_legacy_files(journal: RestoreJournal) -> None:
    """Write each settings file of an older build's ``applying`` journal back to its text
    before the restore, or remove it if it did not exist."""
    for path, text in journal.legacy_files:
        if text is None:
            Path(path).unlink(missing_ok=True)
        else:
            atomic_write_text(Path(path), text)


def remove_restored_config(path: Path) -> None:
    """Remove the ``config.toml`` a restore created, once Undo has put every setting back."""
    path.unlink(missing_ok=True)


def write_journal(data_root: Path, journal: RestoreJournal) -> None:
    atomic_write_text(journal_path(data_root), json.dumps(journal.to_dict()), file_mode=0o600)


def read_journal(data_root: Path) -> RestoreJournal | None:
    """The last restore's journal, or ``None`` when there is nothing to undo.

    Raises ``ValueError`` for a journal this build cannot read (``json`` errors are
    ``ValueError`` too).
    """
    try:
        text = journal_path(data_root).read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    try:
        return RestoreJournal.from_dict(json.loads(text))
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"restore journal is malformed: {exc}") from exc


def clear_journal(data_root: Path) -> None:
    journal_path(data_root).unlink(missing_ok=True)


def protect_replacement(data_root: Path, retired: set[str], winner: str) -> None:
    """A retry inherits local ownership before any local recording is retired."""
    journal = read_journal(data_root)
    if journal is None or journal.undo_expired(clock()):
        return
    if journal.status == "applying":
        raise ValueError("An interrupted restore must be rolled back first.")
    jobs = journal.jobs
    if winner in jobs and retired.difference(jobs):
        jobs = tuple(job for job in jobs if job != winner)
    changed = jobs != journal.jobs
    for snapshot in (journal.preferences_before, journal.preferences_after):
        references = snapshot.get("reference_recordings", {})
        for goal, recording in references.items():
            if recording in retired:
                references[goal] = winner
                changed = True
    if changed:
        write_journal(data_root, replace(journal, jobs=jobs))
