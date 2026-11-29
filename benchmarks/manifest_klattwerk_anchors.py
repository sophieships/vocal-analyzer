"""Synthetic exact-target anchors, constructed lazily from the optional instrument."""

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import klattwerk_anchors
from vocal_analyzer.benchmark_reader.tolerances import suite_metric_tolerances

ARCHIVES = {
    "klattwerk_anchors": ArchiveSpec(
        key="klattwerk_anchors",
        url=klattwerk_anchors.SOURCE_URL,
        format="klattwerk_anchors",
        license_spdx="MIT",
        commercial_use=True,
        redistribution="free",
        note="Project-generated klattwerk 0.2.1 cascade vowels; private source access required.",
    ),
}


def build_manifest() -> SuiteManifest:
    """Retain all catalog back vowels and matched /i/ controls at every F0/tract."""
    return SuiteManifest(
        name="klattwerk-anchors",
        version="v1-klattwerk-0.2.1",
        archives=ARCHIVES,
        entries=tuple(
            CorpusEntry(
                entry_id=anchor.entry_id,
                dataset="klattwerk_anchors",
                archive_key="klattwerk_anchors",
                source_name=f"{anchor.entry_id}.wav",
                speaker_id=anchor.tract,
                language="und",
                bucket="synthetic_formant_anchor",
                expected_stressor="exact cascade targets across F0 and tract settings",
                tags=("formant_anchor", "synthetic", *anchor.tags),
                relation_group=f"klattwerk-{anchor.tract}-{anchor.f0_hz:g}",
                relation_role=anchor.vowel,
                license_note="Project-generated fixture under MIT",
                expected_values=klattwerk_anchors.expected_values(anchor),
                reference_source=klattwerk_anchors.reference_source(anchor),
            )
            for anchor in klattwerk_anchors.anchors()
        ),
        metric_tolerances=suite_metric_tolerances("klattwerk-anchors"),
    )
