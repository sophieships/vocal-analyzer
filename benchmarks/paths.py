"""Filesystem paths used by the local benchmark harness."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
BENCHMARKS_DIR = REPO_ROOT / "benchmarks"
CACHE_DIR = BENCHMARKS_DIR / ".cache"
DOWNLOADS_DIR = CACHE_DIR / "downloads"
CORPUS_DIR = Path(os.environ.get("VOCAL_ANALYZER_CORPUS_CACHE", CACHE_DIR / "corpus"))
NORMALIZED_DIR = Path(os.environ.get("VOCAL_ANALYZER_NORMALIZED_CACHE", CACHE_DIR / "normalized"))
ARTIFACTS_DIR = BENCHMARKS_DIR / ".artifacts"
RUNS_DIR = ARTIFACTS_DIR / "runs"
HISTORY_DIR = ARTIFACTS_DIR / "history"
HISTORY_FILE = HISTORY_DIR / "history.jsonl"
BASELINES_DIR = BENCHMARKS_DIR / "baselines"
PUBLIC_BASELINES_DIR = BASELINES_DIR / "public"
PRIVATE_LOCAL_DIR = BENCHMARKS_DIR / "private_local"
BENCHMARK_CACHE_VERSION = "v2"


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


def _source_hash(module_name: str) -> str:
    path = BENCHMARKS_DIR / f"{module_name}.py"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _archive_cache_payload(suite: str, subset: str) -> list[dict[str, object]]:
    from benchmarks.suites import manifest_for_subset

    manifest = manifest_for_subset(suite, subset)
    entries_by_archive: dict[str, list[str]] = {}
    for entry in manifest.entries:
        entries_by_archive.setdefault(entry.archive_key, []).append(entry.entry_id)

    payload: list[dict[str, object]] = []
    for archive_key in sorted(entries_by_archive):
        spec = manifest.archive(archive_key)
        payload.append(
            {
                "key": spec.key,
                "url": spec.url,
                "format": spec.format,
                "expected_digest": spec.expected_digest,
                "row_ids": sorted(entries_by_archive[archive_key])
                if spec.expected_digest is None
                else None,
            }
        )
    return payload


def corpus_cache_key(suite: str, subset: str) -> str:
    """Return a stable cache key for raw corpus material touched by a subset."""
    payload = _archive_cache_payload(suite, subset)
    digest = hashlib.sha256(
        json.dumps(
            {"cache_version": BENCHMARK_CACHE_VERSION, "archives": payload},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return f"corpus-{suite}-{subset}-{digest[:16]}"


def normalized_cache_key(suite: str, subset: str) -> str:
    """Return a cache key for normalized audio derived from raw corpus material."""
    payload = {
        "corpus": corpus_cache_key(suite, subset),
        "normalize_source_sha256": _source_hash("normalize"),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return f"normalized-{suite}-{subset}-{digest[:16]}"
