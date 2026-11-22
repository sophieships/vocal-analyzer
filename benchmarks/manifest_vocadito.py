"""Vocadito solo-singing excerpts with musician-corrected F0 (#1378)."""

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import vocadito

ARCHIVES = {
    "vocadito": ArchiveSpec(
        key="vocadito",
        url=vocadito.ARCHIVE_URL,
        format="zip",
        expected_digest=vocadito.ARCHIVE_SHA256,
        license_spdx=vocadito.LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note="Vocadito 40 solo-singing excerpts with corrected F0 CSVs (Zenodo 5578807, 58 MB).",
    ),
}

VOCADITO_MANIFEST = SuiteManifest(
    name="vocadito",
    version="v1-corrected-f0",
    archives=ARCHIVES,
    entries=tuple(
        CorpusEntry(
            entry_id=f"vocadito-{track:02d}",
            dataset="vocadito",
            archive_key="vocadito",
            source_name=vocadito.audio_member(track),
            speaker_id=singer,
            language=language,
            bucket="external_pitch_anchor",
            expected_stressor="unaccompanied singing on varied consumer devices",
            tags=("pitch_anchor", "singing", "vocadito"),
            license_note="Vocadito CC-BY-4.0 (Bittner et al. 2021)",
            reference_source=vocadito.reference_source(track, singer),
        )
        for track, singer, language in vocadito.TRACKS
    ),
    metric_tolerances={},
)
