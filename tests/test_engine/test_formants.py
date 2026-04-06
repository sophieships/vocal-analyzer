"""Tests for formant extraction."""

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine import formants as formants_module
from vocal_analyzer.engine.formant_analysis import (
    _score_formant_track,
    prepare_formant_analysis,
    select_formant_ceiling,
    select_formant_ceiling_corridor,
)
from vocal_analyzer.engine.formants import (
    _compute_formant_dispersion_hz,
    _compute_vtl_cm,
    extract_formants,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch


def test_formants_with_voiced_frames(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(sine_200hz, voiced_info=voiced_info)
    assert result.whole_recording is not None
    # A sine wave won't have realistic formants, but values should be non-zero
    assert result.f1_median >= 0
    assert result.num_voiced_frames > 0
    assert result.formant_ceiling_hz == 5500.0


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
    assert result.formant_ceiling_hz == 5500.0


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


def test_extract_formants_mode_both_reuses_one_burg_analysis(monkeypatch: pytest.MonkeyPatch):
    call_count = 0

    class _FakeFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            values = {1: 500.0, 2: 1600.0, 3: 2800.0, 4: 3600.0}
            return values[formant_index]

    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            nonlocal call_count
            call_count += 1
            return _FakeFormant()

        def to_intensity(self, minimum_pitch: float = 75.0):
            return parselmouth.Sound([0.1] * 1000, sampling_frequency=1000).to_intensity(
                minimum_pitch=minimum_pitch
            )

        def get_total_duration(self) -> float:
            return 1.0

    voiced_info = VoicedFrameInfo(
        voiced_times=np.array([0.1, 0.2, 0.3]),
        voiced_mask=np.array([True, True, True]),
        total_frames=3,
    )

    monkeypatch.setattr(
        formants_module,
        "detect_vowel_segments",
        lambda *_args, **_kwargs: [],
    )

    extract_formants(
        _FakeSound(), voiced_info=voiced_info, mode="both", optimize_ceiling=False
    )

    assert call_count == 1


def test_compute_formant_dispersion_uses_regression_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=2700.0,
        f4=3800.0,
    )

    assert dispersion == pytest.approx(1100.0)
    assert _compute_vtl_cm(dispersion) == pytest.approx(15.91, abs=0.01)


def test_compute_formant_dispersion_requires_three_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=None,
        f4=None,
    )

    assert dispersion is None
    assert _compute_vtl_cm(dispersion) is None


def test_compute_formant_dispersion_rejects_zero_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=500.0,
        f3=500.0,
        f4=500.0,
    )

    assert dispersion is None


def test_compute_formant_dispersion_rejects_negative_slope() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=3800.0,
        f2=2700.0,
        f3=1600.0,
        f4=500.0,
    )

    assert dispersion is None


def test_compute_formant_dispersion_allows_exactly_three_usable_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=500.0,
        f2=1600.0,
        f3=2700.0,
        f4=None,
    )

    assert dispersion == pytest.approx(1100.0)


def test_compute_formant_dispersion_ignores_zero_valued_formants() -> None:
    dispersion = _compute_formant_dispersion_hz(
        f1=0.0,
        f2=1600.0,
        f3=2700.0,
        f4=3800.0,
    )

    assert dispersion == pytest.approx(1100.0)


def test_compute_vtl_rejects_implausibly_large_value(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        vtl_cm = _compute_vtl_cm(0.1)

    assert vtl_cm is None
    assert "Discarding implausible VTL" in caplog.text


def test_select_formant_ceiling_uses_pitch_guided_thresholds() -> None:
    assert select_formant_ceiling(None) == 5500.0
    assert select_formant_ceiling(0.0) == 5500.0
    assert select_formant_ceiling(120.0) == 5000.0
    assert select_formant_ceiling(150.0) == 5250.0
    assert select_formant_ceiling(160.0) == 5250.0
    assert select_formant_ceiling(180.0) == 5500.0
    assert select_formant_ceiling(210.0) == 5500.0


def test_select_formant_ceiling_respects_manual_override() -> None:
    assert select_formant_ceiling(120.0, max_formant=5100.0) == 5100.0


# --- Corridor ceiling optimization tests ---


def test_corridor_ceiling_picks_a_ceiling_from_candidates(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    ceiling = select_formant_ceiling_corridor(sine_200hz, voiced_info.voiced_times)
    assert ceiling in (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)


def test_corridor_ceiling_is_deterministic(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    c1 = select_formant_ceiling_corridor(sine_200hz, voiced_info.voiced_times)
    c2 = select_formant_ceiling_corridor(sine_200hz, voiced_info.voiced_times)
    assert c1 == c2


def test_corridor_disabled_gives_old_3tier_result(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, optimize_ceiling=False
    )
    assert result.formant_ceiling_hz == 5500.0


def test_corridor_with_explicit_max_formant_bypasses_search(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, max_formant=5100.0, optimize_ceiling=True
    )
    assert result.formant_ceiling_hz == 5100.0


def test_corridor_with_empty_voiced_times_falls_back(sine_200hz: parselmouth.Sound):
    empty_info = VoicedFrameInfo(
        voiced_times=np.array([]),
        voiced_mask=np.array([]),
        total_frames=0,
    )
    result = extract_formants(sine_200hz, voiced_info=empty_info, optimize_ceiling=True)
    assert result.formant_ceiling_hz == 5500.0


def test_score_formant_track_penalizes_nan_values():
    """Formant tracks with NaN values should score worse than clean tracks."""
    import math

    class _CleanFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]

    class _NanFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            return float("nan")

    times = np.array([0.1, 0.2, 0.3])
    clean_score = _score_formant_track(_CleanFormant(), times)
    nan_score = _score_formant_track(_NanFormant(), times)
    assert math.isfinite(clean_score)
    assert nan_score > clean_score


def test_prepare_formant_analysis_corridor_selects_ceiling(sine_200hz: parselmouth.Sound):
    _, voiced_info = extract_pitch(sine_200hz)
    analysis = prepare_formant_analysis(
        sine_200hz,
        optimize_ceiling=True,
        voiced_times=voiced_info.voiced_times,
    )
    assert analysis.formant_ceiling_hz in (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)


def test_corridor_ceiling_high_f0_synthetic():
    """High-F0 (250 Hz) tone: corridor should still pick a valid ceiling."""
    sr = 44100
    duration = 3.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * 250 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)

    _, voiced_info = extract_pitch(sound)
    ceiling = select_formant_ceiling_corridor(sound, voiced_info.voiced_times)
    assert ceiling in (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)


def test_corridor_whole_recording_stays_primary_source(sine_200hz: parselmouth.Sound):
    """When both modes are present, whole_recording remains the primary source."""
    _, voiced_info = extract_pitch(sine_200hz)
    result = extract_formants(
        sine_200hz, voiced_info=voiced_info, mode="both", optimize_ceiling=True
    )
    assert result.primary_source() == "whole-recording"


def test_corridor_score_prefers_smoother_tracks():
    """A formant track with jumps should score worse than a smooth one."""

    class _SmoothFormant:
        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            base = {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]
            return base + _time * 10  # slow drift

    class _JumpyFormant:
        def __init__(self):
            self._call = 0

        def get_value_at_time(self, formant_index: int, _time: float) -> float:
            self._call += 1
            base = {1: 500.0, 2: 1600.0, 3: 2800.0}[formant_index]
            return base + (500 if self._call % 2 == 0 else 0)

    times = np.linspace(0.1, 1.0, 20)
    smooth_score = _score_formant_track(_SmoothFormant(), times)
    jumpy_score = _score_formant_track(_JumpyFormant(), times)
    assert smooth_score < jumpy_score


def test_prepare_formant_analysis_logs_and_reraises_praat_errors(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _FakeSound:
        def to_formant_burg(self, **_kwargs):
            raise parselmouth.PraatError("burg exploded")

    with caplog.at_level(logging.WARNING), pytest.raises(parselmouth.PraatError):
        prepare_formant_analysis(_FakeSound(), pitch_median_hz=160.0)

    assert "Burg formant analysis failed at 5250 Hz ceiling." in caplog.text
