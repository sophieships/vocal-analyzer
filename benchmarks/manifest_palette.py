"""Research-local continuity rows for the original Palette sentence recordings."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.paths import DOWNLOADS_DIR
from benchmarks.transfer import download_with_retries, verify_digest

SUITE_NAME = "palette"
DATASET_DOI = "10.13020/0fas-n510"
ARCHIVE = ArchiveSpec(
    key="palette_of_voices",
    url=(
        "https://conservancy.umn.edu/server/api/core/bitstreams/"
        "eba88a5d-f80e-4264-80ba-8da61076547d/content"
    ),
    format="zip",
    expected_digest="0b96f85f3de624cfc2c330dab8c0e6d39029490128164a7e190114a43a89fb9c",
    digest_algorithm="sha256",
    license_spdx="CC-BY-NC-ND-3.0-US",
    commercial_use=False,
    redistribution="non_commercial",
    note=f"Local noncommercial research with attribution. https://doi.org/{DATASET_DOI}",
)
_SENTENCE_MEMBER = re.compile(
    r"POV_(?P<speaker>[0-9]{3})/POV_(?P=speaker)_sent[0-9]{2}\.(?P<kind>wav|TextGrid)"
)
_SPEAKERS = 20
_SENTENCES_PER_SPEAKER = 27


def ensure_archive() -> Path:
    """Fetch the pinned ZIP into the benchmark downloads cache."""
    path = DOWNLOADS_DIR / f"{ARCHIVE.key}.zip"
    if path.exists():
        verify_digest(ARCHIVE, path)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        download_with_retries(ARCHIVE, path)
    return path


def build_manifest(members: Iterable[str]) -> SuiteManifest:
    """Join WAVs and TextGrids from the same speaker directory and sentence basename."""
    by_stem: dict[str, dict[str, str]] = {}
    for member in members:
        match = _SENTENCE_MEMBER.fullmatch(member)
        if match is None:
            continue
        stem, _, kind = member.rpartition(".")
        pair = by_stem.setdefault(stem, {})
        if kind in pair:
            raise ValueError(f"Duplicate Palette member: {member}")
        pair[kind] = member

    entries = []
    for stem, pair in sorted(by_stem.items()):
        if pair.keys() != {"wav", "TextGrid"}:
            raise ValueError(f"Unpaired Palette WAV or TextGrid: {stem}")
        basename = PurePosixPath(stem).name
        entries.append(
            CorpusEntry(
                entry_id=f"palette-{basename.lower().replace('_', '-')}",
                dataset=SUITE_NAME,
                archive_key=ARCHIVE.key,
                source_name=PurePosixPath(pair["wav"]).name,
                speaker_id=basename.split("_")[1],
                language="en",
                bucket="palette_sentences",
                expected_stressor="natural connected speech",
                tags=("connected_speech",),
                license_note=f"DOI {DATASET_DOI} ({ARCHIVE.license_spdx})",
                reference_source={"kind": "phone_intervals", "textgrid_member": pair["TextGrid"]},
            )
        )
    return SuiteManifest(
        name=SUITE_NAME,
        version="palette-v1",
        archives={ARCHIVE.key: ARCHIVE},
        entries=tuple(entries),
    )


def load_manifest() -> SuiteManifest:
    """Resolve the 540 sentence rows in the pinned research archive."""
    with ZipFile(ensure_archive()) as archive:
        manifest = build_manifest(archive.namelist())
    if len(manifest.entries) != _SPEAKERS * _SENTENCES_PER_SPEAKER:
        raise ValueError("Expected 540 paired Palette sentence recordings")
    return manifest
