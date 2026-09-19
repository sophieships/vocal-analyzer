"""Filesystem paths for performance benchmarks."""

from __future__ import annotations

from pathlib import Path

from benchmarks.paths import ARTIFACTS_DIR, BENCHMARKS_DIR, CACHE_DIR, IS_CHECKOUT

PERF_DIR = BENCHMARKS_DIR / "perf"
FIXTURES_DIR = (PERF_DIR if IS_CHECKOUT else CACHE_DIR / "perf") / "fixtures"
PERF_ARTIFACTS_DIR = ARTIFACTS_DIR / "perf"
PERF_RUNS_DIR = PERF_ARTIFACTS_DIR / "runs"
PERF_HISTORY_FILE = PERF_ARTIFACTS_DIR / "history.jsonl"
DEFAULT_FIXTURE = FIXTURES_DIR / "sample-recording.wav"
DEFAULT_FIXTURE_GLOB = "sample-recording.*"


def resolve_default_fixture() -> Path:
    """Return the installed default fixture path, if present."""
    matches = sorted(FIXTURES_DIR.glob(DEFAULT_FIXTURE_GLOB))
    if matches:
        return matches[0]
    return DEFAULT_FIXTURE


def ensure_perf_layout() -> None:
    """Create performance benchmark directories."""
    for path in (FIXTURES_DIR, PERF_RUNS_DIR):
        path.mkdir(parents=True, exist_ok=True)
