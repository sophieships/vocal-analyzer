from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import parselmouth
import pytest

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.models import CorpusEntry
from benchmarks.validation import synthetic_formants


def test_synthetic_formant_anchors_fully_cross_profile_f0_and_vowel() -> None:
    anchors = synthetic_formants.FORMANT_ANCHORS

    cells = Counter((anchor.profile, anchor.tags[1], anchor.vowel) for anchor in anchors)

    assert {anchor.profile for anchor in anchors} == {"male_like", "female_like"}
    assert {"low_f0", "mid_f0", "high_f0"} <= {tag for anchor in anchors for tag in anchor.tags}
    assert set(cells.values()) == {1}
    profiles, f0_labels, vowels = (set(axis) for axis in zip(*cells, strict=True))
    assert len(cells) == len(profiles) * len(f0_labels) * len(vowels)
    assert all(anchor.f1_hz > 0 and anchor.f2_hz > anchor.f1_hz for anchor in anchors)


def test_synthetic_materializer_writes_wav_and_provenance(tmp_path: Path) -> None:
    entry = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.entry_id == "synthetic-formant-male_like-low_f0-a"
    )
    destination = tmp_path / entry.normalized_name

    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(entry.archive_key),
        entry,
        destination,
    )

    sound = parselmouth.Sound(str(destination))
    provenance = json.loads(synthetic_formants.provenance_path(destination).read_text())

    assert sound.duration == 1.2
    assert sound.sampling_frequency == 44_100
    assert provenance["source_type"] == "synthetic_formants"
    assert provenance["method"] == synthetic_formants.SYNTHETIC_FORMANT_METHOD
    assert provenance["audio"]["sha256"]
    assert provenance["parameters"]["formants_hz"]["f1"] == 800.0


def test_synthetic_materializer_rejects_unknown_source_name(tmp_path: Path) -> None:
    entry = CorpusEntry(
        entry_id="synthetic-missing",
        dataset="synthetic_formants",
        archive_key="synthetic_formants",
        source_name="missing.wav",
        speaker_id="synthetic",
        language="und",
        bucket="synthetic_formant_anchor",
        expected_stressor="missing fixture",
    )

    with pytest.raises(FileNotFoundError, match=r"missing\.wav"):
        synthetic_formants.materialize_entry(
            GOLD_STANDARD_MANIFEST.archive("synthetic_formants"),
            entry,
            tmp_path / "missing.wav",
        )


def test_synthetic_materializer_honors_force(tmp_path: Path) -> None:
    entry = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.entry_id == "synthetic-formant-male_like-low_f0-a"
    )
    destination = tmp_path / entry.normalized_name

    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(entry.archive_key),
        entry,
        destination,
    )
    first_digest = json.loads(synthetic_formants.provenance_path(destination).read_text())["audio"][
        "sha256"
    ]
    destination.write_bytes(b"stale")

    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(entry.archive_key),
        entry,
        destination,
    )
    assert destination.read_bytes() == b"stale"

    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(entry.archive_key),
        entry,
        destination,
        force=True,
    )
    refreshed_digest = json.loads(synthetic_formants.provenance_path(destination).read_text())[
        "audio"
    ]["sha256"]
    assert destination.read_bytes() != b"stale"
    assert refreshed_digest == first_digest


def test_synthetic_voice_quality_materializer_adds_seeded_noise(tmp_path: Path) -> None:
    clean = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.entry_id == "synthetic-vq-clean-a"
    )
    rough = next(
        entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.entry_id == "synthetic-vq-rough-a"
    )
    clean_path = tmp_path / clean.normalized_name
    rough_path = tmp_path / rough.normalized_name

    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(clean.archive_key),
        clean,
        clean_path,
    )
    synthetic_formants.materialize_entry(
        GOLD_STANDARD_MANIFEST.archive(rough.archive_key),
        rough,
        rough_path,
    )

    clean_sound = parselmouth.Sound(str(clean_path))
    rough_sound = parselmouth.Sound(str(rough_path))
    rough_provenance = json.loads(synthetic_formants.provenance_path(rough_path).read_text())

    assert clean_sound.duration == rough_sound.duration
    assert clean_sound.values.tolist() != rough_sound.values.tolist()
    assert rough_provenance["method"] == synthetic_formants.SYNTHETIC_VQ_METHOD
    assert rough_provenance["parameters"]["noise_ratio"] == 0.04
