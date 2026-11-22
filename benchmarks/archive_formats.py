"""Formats a benchmark corpus source can come in, which the downloader dispatches on."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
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


@dataclass(frozen=True)
class FormatLayout:
    """Where a format's cache file lives and whether the download is one archive file.

    ``direct_source`` formats fetch their members straight from the source, so the
    downloads cache holds no archive file to download or digest.
    """

    suffix: str
    direct_source: bool


ARCHIVE_FORMATS: Mapping[ArchiveFormat, FormatLayout] = MappingProxyType(
    {
        "tar.bz2": FormatLayout(".tar.bz2", direct_source=False),
        "tar.gz": FormatLayout(".tar.gz", direct_source=False),
        "zip": FormatLayout(".zip", direct_source=False),
        "hf_rows": FormatLayout(".json", direct_source=True),
        "mendeley_public_dataset": FormatLayout(".json", direct_source=True),
        "ptdb_tug_http": FormatLayout(".json", direct_source=True),
        "svd_zenodo_zip": FormatLayout(".json", direct_source=True),
        "vctk_zip": FormatLayout(".json", direct_source=True),
        "synthetic_formants": FormatLayout(".json", direct_source=True),
        "klattwerk_anchors": FormatLayout(".json", direct_source=True),
        "pinned_http_files": FormatLayout(".json", direct_source=True),
        "world_resynth": FormatLayout(".json", direct_source=True),
    }
)
