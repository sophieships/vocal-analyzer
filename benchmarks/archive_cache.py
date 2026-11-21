"""Resolve and verify archive files in the benchmark downloads cache."""

from __future__ import annotations

from pathlib import Path

from benchmarks.models import ArchiveSpec
from benchmarks.paths import DOWNLOADS_DIR, ensure_layout
from benchmarks.transfer import download_with_retries, verify_digest

DIRECT_SOURCE_FORMATS = {
    "pinned_http_files",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "svd_zenodo_zip",
    "synthetic_formants",
    "klattwerk_anchors",
    "world_resynth",
}


def _archive_suffix(spec: ArchiveSpec) -> str:
    return {
        "tar.bz2": ".tar.bz2",
        "tar.gz": ".tar.gz",
        "zip": ".zip",
        "hf_rows": ".json",
        "mendeley_public_dataset": ".json",
        "pinned_http_files": ".json",
        "ptdb_tug_http": ".json",
        "svd_zenodo_zip": ".json",
        "synthetic_formants": ".json",
        "klattwerk_anchors": ".json",
        "world_resynth": ".json",
    }[spec.format]


def archive_path(spec: ArchiveSpec) -> Path:
    return DOWNLOADS_DIR / f"{spec.key}{_archive_suffix(spec)}"


def download_archive(
    spec: ArchiveSpec, *, force: bool = False, max_bytes: int | None = None
) -> Path:
    """Download one archive and verify its digest when pinned."""
    if spec.format in DIRECT_SOURCE_FORMATS:
        raise ValueError(f"{spec.format} sources do not materialize a local archive file")
    ensure_layout()
    destination = archive_path(spec)
    if destination.exists() and not force:
        verify_digest(spec, destination)
        return destination
    download_with_retries(spec, destination, max_bytes=max_bytes)
    return destination
