"""File access for small JSON-list record stores.

The practice and assessment logs keep a JSON list of records in the data dir.
Reads are tolerant: an unreadable file reads as empty (field coercion lives in
``models.coercion``). The lock-guarded writes load strictly and move an
unparseable file aside before replacing it.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from vocal_analyzer.storage.atomic import move_aside_unparseable, read_json_for_rewrite

logger = logging.getLogger(__name__)


def read_json_list(path: Path, *, label: str) -> list[object]:
    """Raw entries of a JSON-list record file for a read, tolerating a missing,
    unreadable or non-list file (each reads as empty; the latter two log)."""
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Failed to read %s (%s); ignoring.", path, exc)
        return []
    if not isinstance(data, list):
        logger.warning("%s file %s is not a list; ignoring.", label, path)
        return []
    return data


def read_json_list_for_write(path: Path) -> list[object]:
    """Raw entries of the file a write is about to replace (see ``read_json_for_rewrite``).

    An unparseable file is moved aside at once and reads as empty.
    """
    entries, unparseable = read_json_for_rewrite(path, list)
    if unparseable:
        move_aside_unparseable(path)
    return [] if entries is None else entries
