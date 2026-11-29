"""PVQD connected-speech pilot suite.

The pilot suite adds a tiny, license-clean natural-speech lane for checking
voice-quality/timbre extraction on real CAPE-V sentence recordings. The suite
now uses the full PVQD human-rated natural-speech cohort; it ships only pinned
manifest metadata and downloads selected Mendeley files on demand.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import pvqd
from vocal_analyzer.benchmark_reader.tolerances import suite_metric_tolerances

ARCHIVES: dict[str, ArchiveSpec] = {
    "pvqd_v4": ArchiveSpec(
        key="pvqd_v4",
        url=pvqd.PVQD_PUBLIC_API_URL,
        format="mendeley_public_dataset",
        license_spdx=pvqd.PVQD_LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "PVQD Mendeley Data v4 public API; rated natural-speech WAV files "
            "are downloaded on demand and verified against file-level SHA256/size "
            "metadata."
        ),
    )
}


def _natural_speech_entry(anchor: pvqd.PVQDNaturalSpeechAnchor) -> CorpusEntry:
    human_rated = "human_rated" in anchor.tags
    bucket = "pvqd_rated_natural_speech" if human_rated else "pvqd_natural_speech_pilot"
    expected_stressor = (
        "human-rated PVQD connected-speech CAPE-V voice-quality validation"
        if human_rated
        else "natural connected-speech voice-quality/timbre coverage"
    )
    return CorpusEntry(
        entry_id=anchor.entry_id,
        dataset="pvqd",
        archive_key="pvqd_v4",
        source_name=anchor.filename,
        speaker_id=anchor.entry_id.removeprefix("pvqd-"),
        language="en",
        bucket=bucket,
        expected_stressor=expected_stressor,
        tags=_dedupe_tags(("pvqd", "natural_speech", *anchor.tags)),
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
        metric_tolerances=suite_metric_tolerances("pvqd-pilot"),
    )


def _dedupe_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(tags))


PVQD_PILOT_MANIFEST = SuiteManifest(
    name="pvqd-pilot",
    version="pvqd-rated-v0.1",
    archives=ARCHIVES,
    entries=tuple(
        _natural_speech_entry(anchor) for anchor in pvqd.load_rated_natural_speech_anchors()
    ),
    metric_tolerances=suite_metric_tolerances("pvqd-pilot"),
)
