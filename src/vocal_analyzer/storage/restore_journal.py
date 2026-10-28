"""The last backup restore, recorded so it can be undone (docs/design/redesign/SETTINGS.md).

``last-restore.json`` in the data root lists what the restore added and holds the text that
``preferences.json`` and ``config.toml`` had before it. It is written with status
``applying`` before the first change, so a restore that stopped part way is still undone in
full, and with status ``applied`` after the last change, together with the text the restore
left in each settings file. Undo puts a settings file back only while it still has that
text, so a change made after the restore is kept. A new restore replaces the journal; undoing
removes it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from vocal_analyzer.storage.atomic import atomic_write_text

JOURNAL_NAME = "last-restore.json"
JournalStatus = Literal["applying", "applied"]


@dataclass(frozen=True)
class FileSnapshot:
    """A settings file's text before the restore, and once the restore is applied its text
    after it; ``None`` when the file did not exist."""

    path: str
    text: str | None
    after: str | None = None


@dataclass(frozen=True)
class RestoreJournal:
    status: JournalStatus
    created_at: str
    jobs: tuple[str, ...]
    practice_records: tuple[str, ...]
    #: (name, created_at) of each speaker reference the restore wrote.
    references: tuple[tuple[str, str], ...]
    files: tuple[FileSnapshot, ...]

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "created_at": self.created_at,
            "jobs": list(self.jobs),
            "practice_records": list(self.practice_records),
            "references": [list(item) for item in self.references],
            "files": [
                {"path": item.path, "text": item.text, "after": item.after} for item in self.files
            ],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RestoreJournal:
        status = data["status"]
        if status not in ("applying", "applied"):
            raise ValueError(f"restore journal status {status!r} is unknown")
        return cls(
            status=status,
            created_at=str(data["created_at"]),
            jobs=tuple(str(item) for item in data["jobs"]),
            practice_records=tuple(str(item) for item in data["practice_records"]),
            references=tuple((str(name), str(created)) for name, created in data["references"]),
            files=tuple(
                FileSnapshot(str(item["path"]), item["text"], item["after"])
                for item in data["files"]
            ),
        )


def journal_path(data_root: Path) -> Path:
    return data_root / JOURNAL_NAME


def snapshot(path: Path) -> FileSnapshot:
    try:
        return FileSnapshot(str(path), path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return FileSnapshot(str(path), None)


def put_back(item: FileSnapshot, *, applied: bool) -> bool:
    """Write a settings file back to the text it had before the restore, or remove it if it
    did not exist. After an ``applied`` restore, a file that no longer has the text the
    restore left was changed since, so it is kept and ``False`` is returned."""
    path = Path(item.path)
    if applied and snapshot(path).text != item.after:
        return False
    if item.text is None:
        path.unlink(missing_ok=True)
    else:
        atomic_write_text(path, item.text)
    return True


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
