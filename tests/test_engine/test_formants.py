"""Tests for formant extraction."""

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine import formants as formants_module
from vocal_analyzer.engine.formants import extract_formants
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch


def test_formants_with_voiced_frames(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info)
    assert result.whole_recording is not None
    # A sine wave won't have realistic formants, but values should be non-zero
    assert result.f1_median >= 0
    assert result.num_voiced_frames > 0


def test_formants_whole_mode_only_returns_whole_recording(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="whole")
    assert result.whole_recording is not None
    assert result.per_vowel is None


def test_formants_per_vowel_mode_skips_whole_recording(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="per_vowel")
    assert result.whole_recording is None


def test_formants_with_no_voiced_frames(silence: parselmouth.Sound):
    empty_info = VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([]),
        total_frames=0,
    )
    result = extract_formants(silence, voiced_info=empty_info)
    assert result.whole_recording is not None
    assert result.f1_median == 0.0
    assert result.f2_median == 0.0
    assert result.f3_median == 0.0
    assert result.num_voiced_frames == 0


def test_extract_formants_rejects_invalid_mode(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)

    with pytest.raises(ValueError, match="Unsupported formant mode"):
        extract_formants(sine_200hz, voiced_info=voiced_info, mode="banana")  # type: ignore[arg-type]


def test_extract_formants_falls_back_when_per_vowel_detection_raises_praat_error(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    _, voiced_info = extract_pitch(sine_200hz)

    def _boom(*_args, **_kwargs):
        raise parselmouth.PraatError("degenerate audio")

    monkeypatch.setattr(formants_module, "detect_vowel_segments", _boom)

    with caplog.at_level(logging.WARNING):
        result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="both")

    assert result.whole_recording is not None
    assert result.per_vowel is None
    assert "Per-vowel formant analysis unavailable" in caplog.text


def test_extract_formants_logs_when_no_usable_vowel_segments_are_found(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
):
    _, voiced_info = extract_pitch(sine_200hz)

    monkeypatch.setattr(formants_module, "detect_vowel_segments", lambda *_args, **_kwargs: [])

    with caplog.at_level(logging.INFO):
        result = extract_formants(sine_200hz, voiced_info=voiced_info, mode="per_vowel")

    assert result.whole_recording is None
    assert result.per_vowel is None
    assert "Per-vowel formant analysis found no usable vowel segments." in caplog.text
