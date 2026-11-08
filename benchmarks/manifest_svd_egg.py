"""Saarbrücken Voice Database rows scored against an EGG-derived reference F0.

High and rising-falling (glide) /i a u/ from normal-labelled sessions, balanced by
sex and age band; ``benchmarks.validation.svd`` documents the selection and the
download path. No baseline is blessed for this exploratory suite.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec, SuiteManifest
from benchmarks.validation import svd

ARCHIVES: dict[str, ArchiveSpec] = {
    "svd_healthy": ArchiveSpec(
        key="svd_healthy",
        url=svd.HEALTHY_ZIP_URL,
        format="svd_zenodo_zip",
        license_spdx=svd.LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "SVD healthy.zip on Zenodo 16874898; selected .nsp/-egg.egg members are read "
            "with HTTP range requests after the members' names, CRC-32 and sizes match the "
            "pinned SHA-256."
        ),
    )
}


def build_manifest() -> SuiteManifest:
    return SuiteManifest(
        name="svd-egg",
        version="svd-egg-v2",
        archives=ARCHIVES,
        entries=svd.corpus_entries(svd.read_sessions()),
    )
