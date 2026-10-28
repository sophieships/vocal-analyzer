"""The session list kept in ``history.json`` before the jobs store existed."""

from __future__ import annotations

import json
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


def read_legacy_history(path: Path) -> list[dict]:
    """Read the pre-jobs-store ``history.json`` session list (empty if absent)."""
    if not path.exists() or not path.read_text().strip():
        return []
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(f"{path} must contain a JSON list")
    return [dict(row) for row in payload if isinstance(row, dict)]


def legacy_history_ids(path: Path) -> set[str] | None:
    """Session ids ``migrate --rebuild-index`` would re-index from ``history.json``."""
    try:
        rows = read_legacy_history(path)
    except (OSError, ValueError):
        logger.warning("Keeping deletion receipts: could not read %s.", path, exc_info=True)
        return None
    return {row["id"] for row in rows if isinstance(row.get("id"), str)}
