from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from benchmarks.manifest_gold_standard import GOLD_STANDARD_MANIFEST
from benchmarks.validation import pitch_frame_metrics, ptdb_tug

EXPECTED_PITCH_FIXTURE = Path(__file__).parents[1] / "fixtures" / "ptdb_tug_expected_pitch.fixture"


def test_reference_pitch_values_parses_voiced_frames_only() -> None:
    payload = "\n".join(["0", "100.0", "-1.0", "120.0 0.9", "140.0", ""]) + "\n"

    values = ptdb_tug.reference_pitch_values(payload)

    assert values == {
        "pitch": {
            "mean": 120.0,
            "median": 120.0,
            "percentage_voiced": 3 / 5,
        }
    }


def test_reference_pitch_values_rejects_malformed_ref_text() -> None:
    with pytest.raises(ValueError, match="Malformed PTDB-TUG REF F0 value"):
        ptdb_tug.reference_pitch_values("100.0\nnot-a-number\n")


def test_reference_pitch_values_rejects_all_unvoiced_ref_text() -> None:
    with pytest.raises(ValueError, match="contains no voiced frames"):
        ptdb_tug.reference_pitch_values("0\n-1\n0.0\n")


def test_parse_reference_track_preserves_unvoiced_frames() -> None:
    assert ptdb_tug.parse_reference_track("0\n100.0\n-1\n120.0\n") == [
        0.0,
        100.0,
        -1.0,
        120.0,
    ]


def test_pitch_reference_metrics_cover_frame_error_classes() -> None:
    reference = [0.0, 100.0, 100.0, 100.0, 100.0, 0.0]
    estimated = np.array([0.0, 100.0, 125.0, 200.0, 0.0, 130.0])

    metrics = pitch_frame_metrics.pitch_reference_metrics(reference, estimated)

    assert metrics["frame_count"] == 6
    assert metrics["reference_voiced_frames"] == 4
    assert metrics["estimated_voiced_frames"] == 4
    assert metrics["mutually_voiced_frames"] == 3
    assert metrics["vuv_agreement"] == pytest.approx(4 / 6)
    assert metrics["missing_rate"] == pytest.approx(1 / 4)
    assert metrics["false_voiced_rate"] == pytest.approx(1 / 2)
    assert metrics["gross_pitch_error_rate"] == pytest.approx(2 / 3)
    assert metrics["octave_error_rate"] == pytest.approx(1 / 3)
    assert metrics["fine_pitch_mae_hz"] == 0.0


def test_speaker_partition_rejects_unknown_prefix() -> None:
    with pytest.raises(ValueError, match="Unsupported PTDB-TUG speaker id"):
        ptdb_tug.speaker_partition("X01")


def test_manifest_expected_values_match_committed_reference_fixture() -> None:
    fixture = json.loads(EXPECTED_PITCH_FIXTURE.read_text())
    by_id = {
        entry.entry_id: entry
        for entry in GOLD_STANDARD_MANIFEST.entries
        if entry.dataset == "ptdb_tug"
    }

    assert set(by_id) == set(fixture)
    for entry_id, expected in fixture.items():
        entry = by_id[entry_id]

        assert entry.expected_values == expected["expected_values"]
        assert entry.reference_source is not None
        assert entry.reference_source["reference_url"] == expected["reference_url"]
        assert entry.reference_source["reference_sha256"] == expected["reference_sha256"]
        assert entry.reference_source["reference_size_bytes"] == expected["reference_size_bytes"]


def test_parse_reference_frames_keeps_auxiliary_columns() -> None:
    frames = ptdb_tug.parse_reference_frames("0.0 0.0 89.6 0.07\n201.5 1.0 412.0 0.93\nnan\n")

    assert frames.shape == (3, 4)
    assert frames[1].tolist() == [201.5, 1.0, 412.0, 0.93]
    assert frames[0, 2] == 89.6
    assert frames[2, 0] == 0.0
    assert np.isnan(frames[2, 1:]).all()
