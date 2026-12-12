"""Tests for the formant-corrected H1*-H2* and H1*-A3* extraction."""

from __future__ import annotations

import numpy as np
import parselmouth
import pytest

from tests.helpers.resonator import reference_resonator_db
from vocal_analyzer.engine.saved import BurgTrack
from vocal_analyzer.engine.voice_quality import (
    extract_corrected_voice_quality,
)


def _measure(rate, pitch, f3):
    t = np.arange(rate) / rate
    samples = sum(
        a * np.sin(2 * np.pi * hz * t) for a, hz in [(0.4, pitch), (0.2, 2 * pitch), (0.1, 3000)]
    )
    frame = [0.5, 500, 1500, f3, np.nan, np.nan, 60, 90, 110, np.nan, np.nan]
    return extract_corrected_voice_quality(
        parselmouth.Sound(samples, rate),
        pitch_median_hz=pitch,
        formant=BurgTrack(np.array([frame])),
        voiced_times=np.array([0.5]),
    )


@pytest.mark.parametrize("rate", [16384, 32768])
def test_harmonics_use_the_canonical_correction_rate(rate):
    result = _measure(rate, 125, 3000)
    assert result is not None
    assert result.raw_h1_h2_db == 6.02
    assert result.preferred_metric == "h1_a3"
    assert result.preferred_value() == 2.9
    pairs = [(500, 60), (1500, 90)]

    def gain(hz):
        return sum(reference_resonator_db(hz, f, b, 16000) for f, b in pairs)

    assert result.corrected_h1_h2_db == pytest.approx(6.02 + gain(250) - gain(125), abs=0.01)


def test_missing_f3_leaves_corrected_h1_h2_available():
    result = _measure(16384, 125, np.nan)
    assert result.h1_a3_db is None
    assert result.preferred_metric == "corrected_h1_h2"
    assert result.preferred_value() == 8.12


@pytest.mark.parametrize(("pitch", "suppressed"), [(175.0, False), (175.01, True)])
def test_raw_only_suppression_boundary(pitch, suppressed):
    t = np.arange(16384) / 16384
    result = extract_corrected_voice_quality(
        parselmouth.Sound(np.sin(2 * np.pi * 175 * t) + 0.5 * np.sin(2 * np.pi * 350 * t), 16384),
        pitch_median_hz=pitch,
        formant=None,
        voiced_times=np.array([]),
    )
    assert result.raw_h1_h2_db == 6.02
    assert result.raw_h1_h2_suppressed_at_high_f0 is suppressed
    assert result.preferred_metric == (None if suppressed else "raw_h1_h2")
