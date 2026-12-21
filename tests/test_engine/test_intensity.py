"""Tests for mean intensity extraction."""

from __future__ import annotations

import numpy as np
import parselmouth

from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.models.results import IntensityResult


def test_extract_intensity_handles_silence() -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    result = extract_intensity(sound, min_pitch=75.0)

    assert result.mean_db == -300.0


def test_extract_intensity_returns_none_for_less_than_one_window():
    sound = parselmouth.Sound(np.ones(100), sampling_frequency=16000)
    assert extract_intensity(sound, min_pitch=75).mean_db is None


def test_intensity_result_none_round_trip() -> None:
    result = IntensityResult(mean_db=None)

    data = result.to_dict()

    assert "mean_db" not in data
    assert IntensityResult.from_dict(data) == result
