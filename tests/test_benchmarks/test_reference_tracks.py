import numpy as np
import pytest

from benchmarks.validation.reference_tracks import agreement_labels, score_masked_reference


def test_masked_reference_frames_are_left_out_and_counted() -> None:
    reference = np.array([100.0, np.nan, 0.0, 200.0])
    estimated = np.array([100.0, 300.0, 0.0, 100.0])

    metrics = score_masked_reference(reference, estimated)

    assert metrics["frame_count"] == 3
    assert metrics["masked_frames"] == 1
    assert metrics["vuv_agreement"] == 1.0
    assert metrics["gross_pitch_error_rate"] == 0.5
    assert metrics["octave_error_rate"] == 0.5


def test_masked_reference_refuses_tracks_on_different_grids() -> None:
    with pytest.raises(ValueError, match="one frame grid"):
        score_masked_reference(np.array([100.0, 110.0]), np.array([100.0]))


def test_agreement_labels_keep_agreed_frames_and_mark_disagreement_ambiguous() -> None:
    ac = np.array([200.0, 200.0, 200.0, 0.0, 200.0, np.nan])
    cc = np.array([201.0, 400.0, 0.0, 0.0, 206.0, 0.0])

    labels = agreement_labels(ac, cc, tolerance_cents=50.0)

    # 200 vs 201 Hz is 8.6 cents (agreed); 200 vs 206 Hz is 51.2 cents (ambiguous);
    # an octave split or one-sided voicing is ambiguous; both unvoiced is 0.
    assert labels[0] == 200.0
    assert np.isnan(labels[1])
    assert np.isnan(labels[2])
    assert labels[3] == 0.0
    assert np.isnan(labels[4])
    assert labels[5] == 0.0
