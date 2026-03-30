"""Filesystem paths used by the local benchmark harness."""

from __future__ import annotations

from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
CACHE_DIR = BENCHMARKS_DIR / ".cache"
DOWNLOADS_DIR = CACHE_DIR / "downloads"
CORPUS_DIR = CACHE_DIR / "corpus"
NORMALIZED_DIR = CACHE_DIR / "normalized"
ARTIFACTS_DIR = BENCHMARKS_DIR / ".artifacts"
RUNS_DIR = ARTIFACTS_DIR / "runs"
HISTORY_DIR = ARTIFACTS_DIR / "history"
HISTORY_FILE = HISTORY_DIR / "history.jsonl"
BASELINES_DIR = BENCHMARKS_DIR / "baselines"
PUBLIC_BASELINES_DIR = BASELINES_DIR / "public"
PRIVATE_LOCAL_DIR = BENCHMARKS_DIR / "private_local"


def ensure_layout() -> None:
    """Create the local benchmark directories that are safe to materialize."""
    for path in (
        DOWNLOADS_DIR,
        CORPUS_DIR,
        NORMALIZED_DIR,
        RUNS_DIR,
        HISTORY_DIR,
        PUBLIC_BASELINES_DIR,
        PRIVATE_LOCAL_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)

