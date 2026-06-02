"""PVQD connected-speech pilot suite.

The pilot suite adds a tiny, license-clean natural-speech lane for checking
voice-quality/timbre extraction on real CAPE-V sentence recordings. It ships
only manifest metadata and downloads selected Mendeley files on demand.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import pvqd

ARCHIVES: dict[str, ArchiveSpec] = {
    "pvqd_v4": ArchiveSpec(
        key="pvqd_v4",
        url=pvqd.PVQD_PUBLIC_API_URL,
        format="mendeley_public_dataset",
        license_spdx=pvqd.PVQD_LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "PVQD Mendeley Data v4 public API; selected WAV files are downloaded "
            "on demand and verified against file-level SHA256/size metadata."
        ),
    )
}


def _natural_speech_entry(anchor: pvqd.PVQDNaturalSpeechAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=anchor.entry_id,
        dataset="pvqd",
        archive_key="pvqd_v4",
        source_name=anchor.filename,
        speaker_id=anchor.entry_id.removeprefix("pvqd-"),
        language="en",
        bucket="pvqd_natural_speech_pilot",
        expected_stressor="natural connected-speech voice-quality/timbre coverage",
        tags=("pvqd", "natural_speech_pilot", *anchor.tags),
        license_note=f"PVQD {pvqd.PVQD_LICENSE}; attribution required",
        reference_source=pvqd.reference_source(anchor),
    )


def rated_cohort_manifest(
    anchors: tuple[pvqd.PVQDNaturalSpeechAnchor, ...],
) -> SuiteManifest:
    """Return a PVQD manifest for the full human-rated cohort."""
    return SuiteManifest(
        name="pvqd-pilot",
        version="pvqd-rated-v0.1",
        archives=ARCHIVES,
        entries=tuple(_natural_speech_entry(anchor) for anchor in anchors),
    )


PVQD_PILOT_MANIFEST = SuiteManifest(
    name="pvqd-pilot",
    version="pvqd-pilot-v0.1",
    archives=ARCHIVES,
    entries=tuple(_natural_speech_entry(anchor) for anchor in pvqd.NATURAL_SPEECH_ANCHORS),
)
