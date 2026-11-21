"""Resolve and verify archive files in the benchmark downloads cache."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from benchmarks.download_io import _provenance_path, _write_json_atomic
from benchmarks.models import ArchiveSpec
from benchmarks.paths import DOWNLOADS_DIR, ensure_layout
from benchmarks.transfer import download_with_retries, hash_file, verify_digest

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
    destination = archive_path(spec)
    if destination.exists() and not force:
        verify_digest(spec, destination)
        return destination
    ensure_layout()
    download_with_retries(spec, destination, max_bytes=max_bytes)
    return destination


def cached_file_matches(path: Path, source: Mapping[str, object]) -> bool:
    """Check a cached file against the receipt ``publish_with_receipt`` wrote for it."""
    if not path.is_file():
        return False
    try:
        receipt = json.loads(_provenance_path(path).read_bytes())
    except (FileNotFoundError, ValueError):
        return False
    return receipt == {**source, "sha256": hash_file(path, "sha256")}


def publish_with_receipt(temporary: Path, destination: Path, source: Mapping[str, object]) -> None:
    """Move a finished file into place beside a receipt of its bytes, hashed before the move."""
    digest = hash_file(temporary, "sha256")
    temporary.replace(destination)
    _write_json_atomic(_provenance_path(destination), {**source, "sha256": digest})
