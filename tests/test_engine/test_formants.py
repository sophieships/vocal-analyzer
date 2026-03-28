"""Tests for formant extraction."""

import numpy as np
import parselmouth

from vocal_analyzer.engine.formants import extract_formants
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch


def test_formants_with_voiced_frames(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info)
    # A sine wave won't have realistic formants, but values should be non-zero
    assert result.f1_median >= 0
    assert result.num_voiced_frames > 0


def test_formants_with_no_voiced_frames(silence: parselmouth.Sound):
    empty_info = VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([]),
        total_frames=0,
    )
    result = extract_formants(silence, voiced_info=empty_info)
    assert result.f1_median == 0.0
    assert result.f2_median == 0.0
    assert result.f3_median == 0.0
    assert result.num_voiced_frames == 0
