"""Munson-Dolquist 2025 suite: 242 sentence WAVs from 20 masculine-presenting speakers.

Ten speakers identified as trans or nonbinary. The rows are continuity rows for every
displayed metric; the authors' acoustics and listener shares stay out of the suite and
are read only by ``benchmarks.validation.munson_dolquist_report``.
"""

from __future__ import annotations

from collections.abc import Iterable

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import munson_dolquist as md

ARCHIVES: dict[str, ArchiveSpec] = {
    "munson_dolquist_osf": ArchiveSpec(
        key="munson_dolquist_osf",
        url=md.OSF_PROJECT_URL,
        format="pinned_http_files",
        license_spdx=md.LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "OSF project n3twm; each WAV is downloaded on demand from its own OSF URL "
            "and verified against its SHA256 in the OSF listing, which is itself pinned."
        ),
    )
}


def _entry(stimulus: md.Stimulus) -> CorpusEntry:
    return CorpusEntry(
        entry_id=f"md-{stimulus.stem.lower().replace('_', '-')}",
        dataset="munson_dolquist",
        archive_key="munson_dolquist_osf",
        source_name=stimulus.filename,
        speaker_id=f"pov-{stimulus.speaker}",
        language="en",
        bucket="munson_dolquist_rated" if stimulus.rated else "munson_dolquist_unrated",
        expected_stressor=(
            "connected speech from a gender-diverse speaker set"
            if stimulus.condition == "original"
            else f"resynthesised stimulus ({md.CONDITION_LABELS[stimulus.condition]})"
        ),
        tags=("munson_dolquist", "connected_speech", f"condition_{stimulus.condition}"),
        license_note=f"Munson & Dolquist 2025, {md.LICENSE}; attribution required",
        reference_source={
            "kind": "pinned_http_file",
            "url": stimulus.url,
            "sha256": stimulus.sha256,
            "size_bytes": stimulus.size_bytes,
            "filename": stimulus.filename,
            "dataset_doi": md.PAPER_DOI,
            "condition": stimulus.condition,
        },
    )


def build_manifest(stimuli: Iterable[md.Stimulus]) -> SuiteManifest:
    return SuiteManifest(
        name="munson-dolquist",
        version="munson-dolquist-v1",
        archives=ARCHIVES,
        entries=tuple(_entry(stimulus) for stimulus in stimuli),
    )


def load_manifest() -> SuiteManifest:
    """Build the suite from the cached stimulus manifest, fetching the OSF listing on first use."""
    return build_manifest(md.load_stimuli())
