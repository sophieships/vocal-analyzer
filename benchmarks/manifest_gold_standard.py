"""External-reference benchmark suite.

The gold-standard suite carries rows with ``expected_values`` backed by
externally sourced acoustic references. The first v0.2 anchor is PTDB-TUG
pitch: microphone speech is analyzed by Vocal Analyzer and compared with the
paired laryngograph-derived REF F0 track. This is an acoustic pitch anchor,
not perceptual validation.
"""

from __future__ import annotations

from benchmarks.models import ArchiveSpec, CorpusEntry, SuiteManifest
from benchmarks.tolerances import MetricTolerance
from benchmarks.validation import ptdb_tug

ARCHIVES: dict[str, ArchiveSpec] = {
    "ptdb_tug_speech_data": ArchiveSpec(
        key="ptdb_tug_speech_data",
        url=ptdb_tug.PTDB_TUG_BASE_URL,
        format="ptdb_tug_http",
        license_spdx=ptdb_tug.PTDB_TUG_LICENSE,
        commercial_use=True,
        redistribution="attribution",
        note=(
            "PTDB-TUG official per-file HTTP tree; downloads selected MIC WAVs "
            "and paired REF F0 sidecars on demand."
        ),
    )
}

PITCH_ANCHORS: tuple[ptdb_tug.PTDBPitchAnchor, ...] = (
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="F01",
        utterance_id="si455",
        reference_mean_hz=191.3704938327647,
        reference_median_hz=190.252983093,
        reference_voiced_fraction=0.17346938775510204,
        reference_sha256="03579d40d477b050ee29979d4132a317ed5db9243921c64bb22de9262b317b43",
        reference_size_bytes=29896,
        tags=("female", "read_speech", "laryngograph_ref"),
    ),
    ptdb_tug.PTDBPitchAnchor(
        speaker_id="M01",
        utterance_id="sx8",
        reference_mean_hz=107.38096450546611,
        reference_median_hz=106.683158875,
        reference_voiced_fraction=0.24147339699863574,
        reference_sha256="0390f995e5a0962b0a286cc4ed698e3a9dc6eb58f89903238cdbe8ade171b39c",
        reference_size_bytes=28563,
        tags=("male", "read_speech", "laryngograph_ref"),
    ),
)


def _entry(anchor: ptdb_tug.PTDBPitchAnchor) -> CorpusEntry:
    return CorpusEntry(
        entry_id=f"ptdb-tug-{anchor.speaker_id.lower()}-{anchor.utterance_id}",
        dataset="ptdb_tug",
        archive_key="ptdb_tug_speech_data",
        source_name=ptdb_tug.audio_source_name(anchor.speaker_id, anchor.utterance_id),
        speaker_id=anchor.speaker_id,
        language="en",
        bucket="external_pitch_anchor",
        expected_stressor="laryngograph-derived F0 reference",
        tags=("gold_standard", "pitch_anchor", "ptdb_tug", *anchor.tags),
        license_note="PTDB-TUG ODbL-1.0",
        expected_values=ptdb_tug.expected_values(anchor),
        reference_source=ptdb_tug.reference_source(anchor),
    )


ENTRIES: tuple[CorpusEntry, ...] = tuple(_entry(anchor) for anchor in PITCH_ANCHORS)

GOLD_STANDARD_MANIFEST = SuiteManifest(
    name="gold-standard",
    version="v0.2-pitch-anchor",
    archives=ARCHIVES,
    entries=ENTRIES,
    metric_tolerances={
        "pitch.mean": MetricTolerance(absolute=15.0, relative=0.08),
        "pitch.median": MetricTolerance(absolute=15.0, relative=0.08),
        "pitch.percentage_voiced": MetricTolerance(absolute=0.25, relative=0.15),
    },
)
