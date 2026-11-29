"""Append-only local benchmark history."""

from __future__ import annotations

import json
import warnings
from typing import TypedDict, cast

from vocal_analyzer.benchmark_reader.paths import HISTORY_FILE


class HistoryRecord(TypedDict):
    """Append-only benchmark history row."""

    mode: str
    timestamp: str
    suite: str
    baseline_version: str  # noqa: V107
    branch: str  # noqa: V107
    short_sha: str  # noqa: V107
    dirty: bool  # noqa: V107
    machine: str
    python_version: str
    parselmouth_version: str  # noqa: V107
    pass_count: int  # noqa: V107
    warn_count: int  # noqa: V107
    fail_count: int  # noqa: V107
    artifact_dir: str


def read_history() -> list[HistoryRecord]:
    """Read the local run history, newest last."""
    if not HISTORY_FILE.exists():
        return []
    rows: list[HistoryRecord] = []
    for line_number, line in enumerate(HISTORY_FILE.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            warnings.warn(
                f"Skipping malformed history row {line_number} in {HISTORY_FILE}.",
                stacklevel=2,
            )
            continue
        if isinstance(payload, dict):
            rows.append(cast(HistoryRecord, payload))
    return rows
