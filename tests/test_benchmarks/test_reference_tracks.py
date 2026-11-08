import numpy as np
import pytest

from benchmarks.validation.reference_tracks import score_masked_reference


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
