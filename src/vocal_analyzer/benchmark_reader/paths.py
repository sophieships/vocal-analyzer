"""Filesystem paths for benchmark artifacts in a checkout or installed wheel."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_cache_path, user_data_path

_READER_DIR = Path(__file__).resolve().parent
_IMPORT_ROOT = _READER_DIR.parents[1]
IS_CHECKOUT = _IMPORT_ROOT.name == "src" and (_IMPORT_ROOT.parent / "pyproject.toml").is_file()
REPO_ROOT = _IMPORT_ROOT.parent if IS_CHECKOUT else _IMPORT_ROOT
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
CACHE_DIR = (
    BENCHMARKS_DIR / ".cache" if IS_CHECKOUT else user_cache_path("vocal-analyzer") / "benchmarks"
)
DOWNLOADS_DIR = CACHE_DIR / "downloads"
CORPUS_DIR = Path(os.environ.get("VOCAL_ANALYZER_CORPUS_CACHE", CACHE_DIR / "corpus"))
NORMALIZED_DIR = Path(os.environ.get("VOCAL_ANALYZER_NORMALIZED_CACHE", CACHE_DIR / "normalized"))
ARTIFACTS_DIR = Path(
    os.environ.get(
        "VOCAL_ANALYZER_ARTIFACTS_DIR",
        BENCHMARKS_DIR / ".artifacts"
        if IS_CHECKOUT
        else user_data_path("vocal-analyzer") / "benchmarks",
    )
)
RUNS_DIR = Path(os.environ.get("VOCAL_ANALYZER_RUNS_DIR", ARTIFACTS_DIR / "runs"))
HISTORY_DIR = Path(os.environ.get("VOCAL_ANALYZER_HISTORY_DIR", ARTIFACTS_DIR / "history"))
HISTORY_FILE = HISTORY_DIR / "history.jsonl"
BASELINES_DIR = BENCHMARKS_DIR / "baselines" if IS_CHECKOUT else _READER_DIR / "baseline_data"
PUBLIC_BASELINES_DIR = BASELINES_DIR / "public"
PRIVATE_LOCAL_DIR = (BENCHMARKS_DIR if IS_CHECKOUT else ARTIFACTS_DIR) / "private_local"


def ensure_layout() -> None:  # noqa: V103
    """Create the local benchmark directories that are safe to materialize."""
    for path in (
        DOWNLOADS_DIR,
        CORPUS_DIR,
        NORMALIZED_DIR,
        RUNS_DIR,
        HISTORY_DIR,
        PRIVATE_LOCAL_DIR,
    ):
        path.mkdir(parents=True, exist_ok=True)
