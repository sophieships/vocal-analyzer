"""Filesystem paths for performance benchmarks."""

from __future__ import annotations

from benchmarks.paths import ARTIFACTS_DIR, BENCHMARKS_DIR

PERF_DIR = BENCHMARKS_DIR / "perf"
FIXTURES_DIR = PERF_DIR / "fixtures"
PERF_ARTIFACTS_DIR = ARTIFACTS_DIR / "perf"
PERF_RUNS_DIR = PERF_ARTIFACTS_DIR / "runs"
PERF_HISTORY_FILE = PERF_ARTIFACTS_DIR / "history.jsonl"
DEFAULT_FIXTURE = FIXTURES_DIR / "sample-recording.wav"


def ensure_perf_layout() -> None:
    """Create performance benchmark directories."""
    for path in (FIXTURES_DIR, PERF_RUNS_DIR):
        path.mkdir(parents=True, exist_ok=True)
