"""WORLD-imposed F0 contours on natural envelopes from free-licence suite recordings (#1378)."""

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.validation import world_resynth

ARCHIVES = {
    "world_resynth": ArchiveSpec(
        key="world_resynth",
        url=world_resynth.SOURCE_URL,
        format="world_resynth",
        license_spdx="LicenseRef-CMU-ARCTIC AND CC0-1.0 AND CC-BY-4.0",
        commercial_use=True,
        redistribution="attribution",
        note=(
            "Project-generated WORLD resyntheses of CMU ARCTIC, Thorsten (CC0) and SpAA-LAB "
            "(CC-BY-4.0) recordings; each WAV keeps its source recording's licence."
        ),
    ),
}

WORLD_RESYNTH_MANIFEST = SuiteManifest(
    name="world-resynth",
    version="v1-world-imposed-f0",
    archives=ARCHIVES,
    entries=tuple(
        CorpusEntry(
            entry_id=world_resynth.entry_id(source, contour),
            dataset="world_resynth",
            archive_key="world_resynth",
            source_name=f"{world_resynth.entry_id(source, contour)}.wav",
            speaker_id=source.key,
            language="und",
            bucket="synthetic_pitch_anchor",
            expected_stressor="imposed F0 contour on a natural WORLD envelope",
            tags=("pitch_anchor", "synthetic", source.voice, source.material, contour.shape),
            license_note=f"Derived from {source.entry_id} under {source.license_spdx}",
            reference_source=world_resynth.reference_source(source, contour),
        )
        for source, contour in world_resynth.rows()
    ),
    metric_tolerances={},
)
