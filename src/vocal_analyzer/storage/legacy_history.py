"""The session list kept in ``history.json`` before the jobs store existed."""

from __future__ import annotations

import json
from pathlib import Path


def read_legacy_history(path: Path) -> list[dict]:
    """Read the pre-jobs-store ``history.json`` session list (empty if absent)."""
    if not path.exists() or not path.read_text().strip():
        return []
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(f"{path} must contain a JSON list")
    return [dict(row) for row in payload if isinstance(row, dict)]
