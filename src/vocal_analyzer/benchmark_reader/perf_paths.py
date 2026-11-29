"""Filesystem paths for performance benchmarks."""

from __future__ import annotations

from vocal_analyzer.benchmark_reader.paths import ARTIFACTS_DIR

PERF_ARTIFACTS_DIR = ARTIFACTS_DIR / "perf"
PERF_RUNS_DIR = PERF_ARTIFACTS_DIR / "runs"
PERF_HISTORY_FILE = PERF_ARTIFACTS_DIR / "history.jsonl"
