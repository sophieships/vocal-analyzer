"""Cache identities for downloaded and normalized benchmark corpora."""

from __future__ import annotations

import hashlib
import json

from benchmarks.models import SuiteManifest
from vocal_analyzer.benchmark_reader.paths import BENCHMARKS_DIR

BENCHMARK_CACHE_VERSION = "v2"


def _source_hash(module_name: str) -> str:
    path = BENCHMARKS_DIR / f"{module_name}.py"
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _archive_cache_payload(manifest: SuiteManifest) -> list[dict[str, object]]:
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


def corpus_cache_key(suite: str, subset: str, manifest: SuiteManifest) -> str:
    """Return a stable cache key for raw corpus material touched by a subset.

    ``manifest`` is the subset's manifest, from ``suites.manifest_for_subset``.
    """
    payload = _archive_cache_payload(manifest)
    digest = hashlib.sha256(
        json.dumps(
            {"cache_version": BENCHMARK_CACHE_VERSION, "archives": payload},
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return f"corpus-{suite}-{subset}-{digest[:16]}"


def normalized_cache_key(suite: str, subset: str, manifest: SuiteManifest) -> str:
    """Return a cache key for normalized audio derived from raw corpus material."""
    payload = {
        "corpus": corpus_cache_key(suite, subset, manifest),
        "normalize_source_sha256": _source_hash("normalize"),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return f"normalized-{suite}-{subset}-{digest[:16]}"
