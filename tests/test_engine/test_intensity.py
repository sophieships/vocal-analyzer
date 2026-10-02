"""Tests for mean intensity extraction."""

from __future__ import annotations

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.intensity import extract_intensity
from vocal_analyzer.models.results import IntensityResult


def test_extract_intensity_handles_silence() -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    result = extract_intensity(sound, min_pitch=75.0)

    assert result.mean_db == -300.0


def test_extract_intensity_returns_none_on_praat_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _BoomSound:
        def to_intensity(self, *, minimum_pitch):
            raise parselmouth.PraatError("boom")

    with caplog.at_level(logging.WARNING):
        result = extract_intensity(_BoomSound(), min_pitch=75.0)

    assert result.mean_db is None
    assert "Intensity unavailable" in caplog.text


def test_intensity_result_none_round_trip() -> None:
    result = IntensityResult(mean_db=None)

    data = result.to_dict()

    assert "mean_db" not in data
    assert IntensityResult.from_dict(data) == result
