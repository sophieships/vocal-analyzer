"""Read the saved performance benchmark history."""

from __future__ import annotations

import json
import warnings

from vocal_analyzer.benchmark_reader.perf_paths import PERF_HISTORY_FILE


def read_history() -> list[dict[str, object]]:
    """Read the performance history log, oldest first."""
    if not PERF_HISTORY_FILE.exists():
        return []
    rows: list[dict[str, object]] = []
    try:
        contents = PERF_HISTORY_FILE.read_text()
    except OSError as exc:
        raise ValueError(f"Failed to read history file {PERF_HISTORY_FILE}: {exc}") from exc
    for line_number, line in enumerate(contents.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            warnings.warn(
                f"Skipping malformed performance history row {line_number} in {PERF_HISTORY_FILE}.",
                stacklevel=2,
            )
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows
