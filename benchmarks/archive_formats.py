"""Formats a benchmark corpus source can come in, which the downloader dispatches on."""

from __future__ import annotations

from typing import Literal

ArchiveFormat = Literal[
    "tar.bz2",
    "tar.gz",
    "zip",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "svd_zenodo_zip",
    "vctk_zip",
    "synthetic_formants",
    "klattwerk_anchors",
    "pinned_http_files",
    "world_resynth",
]

VALID_ARCHIVE_FORMATS: tuple[ArchiveFormat, ...] = (
    "tar.bz2",
    "tar.gz",
    "zip",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "svd_zenodo_zip",
    "vctk_zip",
    "synthetic_formants",
    "klattwerk_anchors",
    "pinned_http_files",
    "world_resynth",
)
