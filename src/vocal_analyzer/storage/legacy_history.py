"""The session list kept in ``history.json`` before the jobs store existed."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vocal_analyzer.storage.atomic import atomic_write_text

logger = logging.getLogger(__name__)


def read_legacy_history(path: Path) -> list[dict[str, Any]]:
    """Read the pre-jobs-store ``history.json`` session list (empty if absent)."""
    if not path.exists() or not path.read_text().strip():
        return []
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(f"{path} must contain a JSON list")
    return [dict(row) for row in payload if isinstance(row, dict)]


def settle_legacy_history(
    path: Path,
    *,
    is_live: Callable[[str], bool],
    is_deleted: Callable[[str], bool],
) -> set[str]:
    """Drop deleted sessions' rows, retire the file once every row is live.

    A row is deleted when its session has a deletion receipt and no jobs row.
    Once every remaining row has a jobs row, nothing is left for
    ``migrate --rebuild-index`` to import, so the file is renamed to
    ``history.json.retired``. Rows without an id can never be imported and do
    not hold the file back. Returns the ids of the rows left in ``path``.
    """
    if not path.exists():
        return set()
    rows = read_legacy_history(path)
    kept = [
        row
        for row in rows
        if not isinstance(row.get("id"), str) or is_live(row["id"]) or not is_deleted(row["id"])
    ]
    if len(kept) < len(rows):
        atomic_write_text(path, json.dumps(kept, indent=2))
    ids = {row["id"] for row in kept if isinstance(row.get("id"), str)}
    if all(is_live(session_id) for session_id in ids):
        path.replace(path.with_suffix(".json.retired"))
        return set()
    return ids


def legacy_session_dir(root: Path, job_id: str) -> Path | None:
    """A migrated session's ``sessions/<id>/`` directory, which holds its audio.

    Sessions imported by ``migrate`` keep their audio there rather than in the
    job directory, so deleting the job has to remove both. None when a crafted
    id would resolve outside ``sessions/``.
    """
    sessions = root / "sessions"
    legacy_dir = sessions / job_id
    return legacy_dir if legacy_dir.resolve().parent == sessions.resolve() else None
