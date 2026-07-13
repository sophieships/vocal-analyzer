"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import logging

import numpy as np
import parselmouth
import pytest

from vocal_analyzer.engine.voice_quality import (
    _compute_residual_h1_star,
    _correct_harmonic_amplitude,
    _extract_median_bandwidths,
    _extract_per_frame_h1_star_and_rms,
    _formant_correction_db,
    _peak_amplitude_db_from_fft,
    extract_corrected_voice_quality,
    extract_cpps,
    extract_ltas_measures,
    extract_perturbation_measures,
)


def test_formant_correction_db_is_negligible_when_formant_is_far() -> None:
    correction = _formant_correction_db(200.0, 3000.0, 100.0)

    assert correction == pytest.approx(0.0, abs=0.01)


def test_formant_correction_db_increases_near_formant_center() -> None:
    close = _formant_correction_db(500.0, 500.0, 100.0)
    far = _formant_correction_db(500.0, 1500.0, 100.0)

    assert close > far
    assert close == pytest.approx(3.01, abs=0.01)


def test_formant_correction_db_non_trivial_reference_value() -> None:
    # harmonic=100 Hz, formant=500 Hz, bandwidth=50 Hz
    # damping = 50 / (2*pi) ≈ 7.9577
    # numerator = 7.9577^2 ≈ 63.326
    # denominator = (100-500)^2 + 63.326 = 160063.326
    # correction = 10*log10(1 + 63.326/160063.326) ≈ 0.00172 dB
    result = _formant_correction_db(100.0, 500.0, 50.0)

    assert result == pytest.approx(0.0017, abs=0.0001)


@pytest.mark.parametrize("bandwidth", [0.0, -10.0, float("nan"), float("inf"), None])
def test_formant_correction_db_returns_zero_for_bad_bandwidth(
    bandwidth: float | None,
) -> None:
    assert _formant_correction_db(500.0, 600.0, bandwidth) == 0.0


def test_formant_correction_db_logs_debug_on_invalid_inputs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert _formant_correction_db(500.0, None, None) == 0.0
        assert _formant_correction_db(500.0, 600.0, 0.0) == 0.0
        assert _formant_correction_db(500.0, 600.0, float("nan")) == 0.0

    assert caplog.text.count("Formant correction skipped") == 3


def test_correct_harmonic_amplitude_subtracts_all_corrections() -> None:
    corrected = _correct_harmonic_amplitude(
        12.0,
        500.0,
        [(500.0, 100.0), (1500.0, 100.0)],
    )

    # Hand-computed reference so a shared bug in _formant_correction_db can't
    # pass this test. raw=12.0 minus the two corrections:
    #   c1 = _formant_correction_db(500, 500, 100) ≈ 3.0103 dB
    #   c2 = _formant_correction_db(500, 1500, 100) ≈ 0.0011 dB
    #   round(12.0 - c1 - c2, 2) == 8.99
    assert corrected == pytest.approx(8.99)


def test_correct_harmonic_amplitude_returns_none_for_missing_raw_value() -> None:
    assert _correct_harmonic_amplitude(None, 500.0, [(500.0, 100.0)]) is None


@pytest.mark.parametrize("raw_db", [float("nan"), float("inf"), float("-inf")])
def test_correct_harmonic_amplitude_returns_none_for_non_finite_raw_db(
    raw_db: float,
) -> None:
    assert _correct_harmonic_amplitude(raw_db, 500.0, [(500.0, 100.0)]) is None


def test_extract_median_bandwidths_returns_voiced_frame_medians() -> None:
    class _FakeFormant:
        def __init__(self) -> None:
            self.values = {
                1: {0.1: 80.0, 0.2: 100.0, 0.3: 120.0},
                2: {0.1: 90.0, 0.2: 110.0, 0.3: 130.0},
                3: {0.1: 100.0, 0.2: 140.0, 0.3: 160.0},
            }

        def get_bandwidth_at_time(self, index: int, time: float) -> float:
            return self.values[index].get(time, float("nan"))

    b1, b2, b3 = _extract_median_bandwidths(_FakeFormant(), np.array([0.1, 0.2, 0.3]))

    assert (b1, b2, b3) == (100.0, 110.0, 140.0)


def test_extract_median_bandwidths_returns_none_when_all_values_invalid() -> None:
    class _FakeFormant:
        def get_bandwidth_at_time(self, _index: int, _time: float) -> float:
            return float("nan")

    assert _extract_median_bandwidths(_FakeFormant(), np.array([0.1, 0.2])) == (
        None,
        None,
        None,
    )


def test_extract_corrected_voice_quality_prefers_h1_a3_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    # Pin the metrics the correction module *composes* from the primitives to
    # hand-derived literals, so a regression in how voice_quality_correction
    # wires formant pairs into each harmonic (or its per-stage rounding) can't
    # pass CI while merely staying non-None. Derived independently from the
    # Iseli-Alwan correction C(h,f,b) = 10*log10(1 + d^2/((h-f)^2 + d^2)) with
    # d = b/(2*pi), rounding to 2 dp at each stage exactly as production does:
    #   raw H1=10 @200 Hz, H2=3 @400 Hz, A3=1 @3000 Hz;
    #   F1/F2/F3 = 500/1500/3000 Hz, B1/B2/B3 = 100/120/150 Hz.
    #   corrected H1 = round(10 - C(200,500,100) - C(200,1500,120), 2)  = 9.99
    #   corrected H2 = round(3  - C(400,500,100) - C(400,1500,120), 2)  = 2.89
    #   corrected H1-H2 = round(9.99 - 2.89, 2)                          = 7.10
    #   A3 harmonic # = round(3000/200) = 15 -> 3000 Hz; corrected A3 subtracts
    #   ALL three formant corrections:
    #     round(1 - C(3000,500,100) - C(3000,1500,120) - C(3000,3000,150), 2) = -2.01
    #   corrected H1-A3 = round(9.99 - (-2.01), 2)                       = 12.00
    assert result.corrected_h1_h2_db == pytest.approx(7.1)
    assert result.h1_a3_db == pytest.approx(12.0)
    assert result.preferred_metric == "h1_a3"
    assert result.preferred_value() == result.h1_a3_db


def test_extract_corrected_voice_quality_returns_none_for_h1_a3_without_f3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.h1_a3_db is None
    assert result.preferred_metric == "corrected_h1_h2"


def test_extract_corrected_voice_quality_falls_back_to_raw_when_formants_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None
    assert result.preferred_value() is None


def test_extract_corrected_voice_quality_logs_warning_on_praat_error(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _BoomSound:
        sampling_frequency = 44_100

        def to_spectrum(self):
            raise parselmouth.PraatError("boom")

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            _BoomSound(),
            pitch_median_hz=200.0,
            formant=None,
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is None
    assert "spectrum computation failed" in caplog.text


def test_extract_corrected_voice_quality_propagates_non_praat_errors() -> None:
    class _BadSound:
        sampling_frequency = 44_100

        def to_spectrum(self):
            raise ValueError("unexpected")

    with pytest.raises(ValueError, match="unexpected"):
        extract_corrected_voice_quality(
            _BadSound(),
            pitch_median_hz=200.0,
            formant=None,
            voiced_times=np.array([0.1, 0.2]),
        )


def test_extract_corrected_voice_quality_returns_raw_when_correction_fails(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {200.0: 10.0, 400.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            parselmouth.PraatError("formant extraction failed")
        ),
    )

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=200.0,
            formant=object(),
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None
    assert result.correction_failed is True
    assert "returning raw H1-H2 only" in caplog.text


def test_extract_corrected_voice_quality_marks_correction_failed_at_low_f0(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """At low F0 the raw fallback must record correction_failed=True."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {120.0: 10.0, 240.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            parselmouth.PraatError("formant extraction failed")
        ),
    )

    with caplog.at_level(logging.WARNING):
        result = extract_corrected_voice_quality(
            sound,
            pitch_median_hz=120.0,
            formant=object(),
            voiced_times=np.array([0.1, 0.2]),
        )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.correction_failed is True
    assert "returning raw H1-H2 only" in caplog.text


def test_extract_corrected_voice_quality_with_empty_voiced_times(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {200.0: 10.0, 400.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None


def test_extract_corrected_voice_quality_keeps_low_f0_raw_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {120.0: 10.0, 240.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=120.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.preferred_value() == 7.0


def test_extract_corrected_voice_quality_raw_fallback_at_exactly_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At exactly 175 Hz the raw fallback path must NOT trigger suppression."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {175.0: 10.0, 350.0: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.0,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.preferred_metric == "raw_h1_h2"


def test_extract_corrected_voice_quality_raw_fallback_just_above_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One step above 175 Hz on the raw fallback path the suppression triggers."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {175.1: 10.0, 350.2: 3.0}.get(
            round(target_frequency_hz, 1)
        ),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.1,
        formant=None,
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.preferred_metric is None


def test_extract_corrected_voice_quality_corrected_pipeline_at_exactly_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """At exactly 175 Hz, with no corrected metric, fall back to raw without suppression."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            175.0: 10.0,
            350.0: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )
    # Force the corrected calculation to drop out so the pipeline must
    # decide between raw fallback and high-F0 suppression.
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._correct_harmonic_amplitude",
        lambda *_args, **_kwargs: None,
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.preferred_metric == "raw_h1_h2"
    assert result.raw_h1_h2_suppressed_at_high_f0 is False


def test_extract_corrected_voice_quality_corrected_pipeline_just_above_175_hz(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Just above 175 Hz with no corrected metric the pipeline must suppress raw H1-H2."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            175.1: 10.0,
            350.2: 3.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, None),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._correct_harmonic_amplitude",
        lambda *_args, **_kwargs: None,
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=175.1,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.raw_h1_h2_db == 7.0
    assert result.corrected_h1_h2_db is None
    assert result.h1_a3_db is None
    assert result.preferred_metric is None
    assert result.raw_h1_h2_suppressed_at_high_f0 is True


# ── _peak_amplitude_db_from_fft ─────────────────────────────────────────


def test_peak_amplitude_db_from_fft_finds_peak_in_search_window() -> None:
    freqs = np.array([0.0, 100.0, 200.0, 300.0, 400.0])
    magnitudes = np.array([0.0, 0.5, 1.0, 0.3, 0.1])

    result = _peak_amplitude_db_from_fft(magnitudes, freqs, 200.0, 50.0)

    assert result == pytest.approx(0.0, abs=0.01)  # 20*log10(1.0) = 0


def test_peak_amplitude_db_from_fft_returns_none_when_no_bins_in_window() -> None:
    freqs = np.array([0.0, 100.0, 200.0])
    magnitudes = np.array([0.0, 0.5, 1.0])

    assert _peak_amplitude_db_from_fft(magnitudes, freqs, 500.0, 10.0) is None


def test_peak_amplitude_db_from_fft_returns_none_for_silent_region() -> None:
    freqs = np.array([0.0, 100.0, 200.0])
    magnitudes = np.array([0.0, 0.0, 0.0])

    assert _peak_amplitude_db_from_fft(magnitudes, freqs, 100.0, 50.0) is None


# ── _extract_per_frame_h1_star_and_rms ──────────────────────────────────


def test_extract_per_frame_h1_star_and_rms_on_tonal_signal() -> None:
    """A pure tone at f0 should produce finite per-frame H1* and RMS values."""
    sr = 44_100
    duration = 0.5
    f0 = 200.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * f0 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)
    voiced_times = np.arange(0.05, 0.45, 0.01)

    h1_star, rms_db = _extract_per_frame_h1_star_and_rms(
        sound,
        f0,
        voiced_times,
        [(500.0, 100.0), (1500.0, 120.0)],
    )

    assert len(h1_star) > 0
    assert len(h1_star) == len(rms_db)
    assert np.all(np.isfinite(h1_star))
    assert np.all(np.isfinite(rms_db))


def test_extract_per_frame_h1_star_and_rms_on_silence() -> None:
    """Silent audio should yield empty arrays."""
    sr = 44_100
    sound = parselmouth.Sound(np.zeros(sr), sampling_frequency=sr)

    h1_star, rms_db = _extract_per_frame_h1_star_and_rms(
        sound,
        200.0,
        np.array([0.1, 0.2, 0.3]),
        [(500.0, 100.0)],
    )

    assert len(h1_star) == 0
    assert len(rms_db) == 0


# ── _compute_residual_h1_star ───────────────────────────────────────────


def test_compute_residual_h1_star_basic_regression() -> None:
    """When H1* is perfectly predicted by RMS, median residual should be near zero."""
    rng = np.random.default_rng(42)
    n = 50
    rms = rng.uniform(-40, -20, n)
    h1_star = 2.0 * rms + 5.0

    result = _compute_residual_h1_star(h1_star, rms)

    assert result is not None
    assert result == pytest.approx(0.0, abs=0.01)


def test_compute_residual_h1_star_nonzero_residual() -> None:
    """When H1* has a component uncorrelated with RMS, the residual captures it."""
    rng = np.random.default_rng(42)
    n = 50
    rms = rng.uniform(-40, -20, n)
    h1_star = 1.5 * rms + 10.0 + rng.normal(0, 0.5, n)

    result = _compute_residual_h1_star(h1_star, rms)

    assert result is not None
    assert abs(result) < 1.0


def test_compute_residual_h1_star_returns_none_too_few_frames() -> None:
    h1_star = np.array([1.0, 2.0, 3.0])
    rms = np.array([10.0, 20.0, 30.0])

    assert _compute_residual_h1_star(h1_star, rms) is None


def test_compute_residual_h1_star_returns_none_constant_rms() -> None:
    """Constant RMS means zero variance; regression is degenerate."""
    h1_star = np.arange(10, dtype=float)
    rms = np.full(10, -30.0)

    assert _compute_residual_h1_star(h1_star, rms) is None


def test_compute_residual_h1_star_pins_reference_value() -> None:
    """Deterministic reference value for the residual-H1* regression math.

    The existing residual tests use random inputs and only assert approx-zero or
    a loose bound, so a change from median-of-residuals to mean, or dropping the
    OLS intercept, could slip through. Here H1* = 1.5*rms + 8 with two injected
    offsets (+2 at index 3, -1 at index 7) over 10 frames. The OLS best fit
    absorbs most of the offsets; the median residual is -0.10, derived
    independently via numpy least-squares (not the code under test).
    """
    rms = np.array([-40.0, -38.0, -36.0, -34.0, -32.0, -30.0, -28.0, -26.0, -24.0, -22.0])
    h1_star = np.array([-52.0, -49.0, -46.0, -41.0, -40.0, -37.0, -34.0, -32.0, -28.0, -25.0])

    assert _compute_residual_h1_star(h1_star, rms) == pytest.approx(-0.1)


# ── Residual H1* in the extraction pipeline ─────────────────────────────


def test_extract_corrected_voice_quality_prefers_residual_h1_when_available(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When per-frame extraction yields enough data, residual_h1 should top the ladder."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )
    rng = np.random.default_rng(99)
    n = 20
    fake_h1 = rng.uniform(5, 15, n)
    fake_rms = rng.uniform(-40, -20, n)
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_per_frame_h1_star_and_rms",
        lambda *_args, **_kwargs: (fake_h1, fake_rms),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.residual_h1_db is not None
    assert result.preferred_metric == "residual_h1"
    assert result.preferred_value() == result.residual_h1_db


def test_extract_corrected_voice_quality_falls_back_to_h1_a3_when_residual_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When per-frame extraction yields too few frames, ladder falls through to h1_a3."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._peak_amplitude_db",
        lambda _spectrum, target_frequency_hz, **_kwargs: {
            200.0: 10.0,
            400.0: 3.0,
            3000.0: 1.0,
        }.get(round(target_frequency_hz, 1)),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_formants",
        lambda *_args, **_kwargs: (500.0, 1500.0, 3000.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_median_bandwidths",
        lambda *_args, **_kwargs: (100.0, 120.0, 150.0),
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality._extract_per_frame_h1_star_and_rms",
        lambda *_args, **_kwargs: (np.array([1.0, 2.0]), np.array([10.0, 20.0])),
    )

    result = extract_corrected_voice_quality(
        sound,
        pitch_median_hz=200.0,
        formant=object(),
        voiced_times=np.array([0.1, 0.2]),
    )

    assert result is not None
    assert result.residual_h1_db is None
    assert result.h1_a3_db is not None
    assert result.preferred_metric == "h1_a3"


def test_compute_residual_h1_star_boundary_at_exactly_min_frames() -> None:
    """Exactly _MIN_FRAMES_FOR_RESIDUAL (10) frames should produce a result."""
    rng = np.random.default_rng(42)
    n = 10
    rms = rng.uniform(-40, -20, n)
    h1_star = 2.0 * rms + 5.0

    result = _compute_residual_h1_star(h1_star, rms)

    assert result is not None


def test_compute_residual_h1_star_boundary_one_below_min_frames() -> None:
    """One frame below _MIN_FRAMES_FOR_RESIDUAL (9) must return None."""
    rng = np.random.default_rng(42)
    n = 9
    rms = rng.uniform(-40, -20, n)
    h1_star = 2.0 * rms + 5.0

    assert _compute_residual_h1_star(h1_star, rms) is None


# ── extract_cpps ──────────────────────────────────────────────────────


def test_extract_cpps_returns_high_value_for_periodic_signal() -> None:
    """A harmonic signal should produce a high CPPS (strong cepstral peak)."""
    sr = 44_100
    duration = 1.0
    f0 = 200.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = np.sin(2 * np.pi * f0 * t) + 0.5 * np.sin(2 * np.pi * 2 * f0 * t)
    sound = parselmouth.Sound(samples, sampling_frequency=sr)

    cpps = extract_cpps(sound)

    assert cpps is not None
    assert cpps > 10.0  # periodic signals should score well above noise floor


def test_extract_cpps_returns_low_value_for_noise() -> None:
    """White noise should produce a low CPPS (weak cepstral peak)."""
    sr = 44_100
    rng = np.random.default_rng(42)
    noise = rng.normal(0, 0.5, sr)
    sound = parselmouth.Sound(noise, sampling_frequency=sr)

    cpps = extract_cpps(sound)

    assert cpps is not None
    assert cpps < 10.0  # noise should score much lower than periodic signals


def test_extract_cpps_returns_none_for_silence() -> None:
    """Silent audio should return None (CPPS is non-positive)."""
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert extract_cpps(sound) is None


def test_extract_cpps_returns_none_on_praat_error() -> None:
    """When the Praat cepstral pipeline fails, return None and log a warning."""

    class _BoomSound:
        pass  # not a valid Sound — will cause PraatError

    # praat.call will raise PraatError on an invalid object
    assert extract_cpps(_BoomSound()) is None


def test_extract_cpps_periodic_higher_than_noise() -> None:
    """CPPS for a periodic signal must exceed CPPS for noise."""
    sr = 44_100
    t = np.linspace(0, 1.0, sr, endpoint=False)
    periodic = parselmouth.Sound(np.sin(2 * np.pi * 200 * t), sampling_frequency=sr)
    rng = np.random.default_rng(42)
    noise = parselmouth.Sound(rng.normal(0, 0.5, sr), sampling_frequency=sr)

    cpps_periodic = extract_cpps(periodic)
    cpps_noise = extract_cpps(noise)

    assert cpps_periodic is not None
    assert cpps_noise is not None
    assert cpps_periodic > cpps_noise


# ── extract_perturbation_measures ────────────────────────────────────


def test_extract_perturbation_measures_returns_low_values_for_periodic_signal() -> None:
    sr = 44_100
    duration = 1.0
    f0 = 200.0
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    sound = parselmouth.Sound(np.sin(2 * np.pi * f0 * t), sampling_frequency=sr)

    measures = extract_perturbation_measures(
        sound,
        pitch_floor_hz=75.0,
        pitch_ceiling_hz=300.0,
    )

    assert measures is not None
    assert measures.jitter_local_percent is not None
    assert measures.shimmer_local_percent is not None
    assert measures.jitter_local_percent < 0.1
    assert measures.shimmer_local_percent < 0.1


def test_extract_perturbation_measures_returns_none_for_invalid_pitch_bounds() -> None:
    sound = parselmouth.Sound(np.zeros(44_100), sampling_frequency=44_100)

    assert (
        extract_perturbation_measures(
            sound,
            pitch_floor_hz=300.0,
            pitch_ceiling_hz=75.0,
        )
        is None
    )


def test_extract_perturbation_measures_returns_none_when_point_process_fails() -> None:
    class _BoomSound:
        pass

    assert (
        extract_perturbation_measures(
            _BoomSound(),  # type: ignore[arg-type]
            pitch_floor_hz=75.0,
            pitch_ceiling_hz=300.0,
        )
        is None
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"jitter_local_percent": float("nan"), "shimmer_local_percent": None},
        {"jitter_local_percent": -0.5, "shimmer_local_percent": None},
        {"jitter_local_percent": None, "shimmer_local_percent": -0.5},
    ],
)
def test_perturbation_measures_reject_invalid_field(
    kwargs: dict[str, float | None],
) -> None:
    from vocal_analyzer.engine.voice_quality import PerturbationMeasures

    with pytest.raises(ValueError, match="must be finite and non-negative"):
        PerturbationMeasures(**kwargs)


def test_extract_perturbation_measures_pins_fraction_to_percent_conversion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin the Praat-fraction -> percent conversion and the jitter/shimmer wiring.

    Praat computes the raw perturbation *fractions*; our code multiplies by 100
    and rounds to 3 dp (round(frac * 100, 3)) and must route each fraction to the
    matching field. The real jitter/shimmer numbers are Praat's and vary per
    platform, so instead we feed known fractions through a fake praat.call and
    pin the resulting percents. This catches a unit-convention change (e.g.
    treating the value as already-a-percent), a rounding change, or a
    jitter/shimmer field swap -- none of which would crash.

      jitter  frac 0.0123456 -> round(1.23456, 3) = 1.235 %
      shimmer frac 0.0089    -> round(0.89, 3)     = 0.89 %
    """
    import vocal_analyzer.engine.voice_quality_perturbation as vqp

    point_process = object()

    def fake_call(target: object, command: str, *args: object) -> object:
        if command == "To PointProcess (periodic, cc)":
            return point_process
        if command == "Get jitter (local)":
            return 0.0123456
        if command == "Get shimmer (local)":
            return 0.0089
        raise AssertionError(f"unexpected praat command {command!r}")

    monkeypatch.setattr(vqp.praat, "call", fake_call)

    measures = extract_perturbation_measures(
        parselmouth.Sound(np.zeros(4_410), sampling_frequency=44_100),
        pitch_floor_hz=75.0,
        pitch_ceiling_hz=300.0,
    )

    assert measures is not None
    assert measures.jitter_local_percent == pytest.approx(1.235)
    assert measures.shimmer_local_percent == pytest.approx(0.89)


# ── extract_ltas_measures ─────────────────────────────────────────────


def _low_band_harmonic_sound(sr: int = 44_100, duration: float = 1.0) -> parselmouth.Sound:
    """Sound with energy concentrated in 200-800 Hz; mimics low-band-dominant voice."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = sum(np.sin(2 * np.pi * f * t) for f in (200.0, 400.0, 600.0, 800.0))
    return parselmouth.Sound(samples / 4.0, sampling_frequency=sr)


def _high_band_harmonic_sound(sr: int = 44_100, duration: float = 1.0) -> parselmouth.Sound:
    """Sound with energy concentrated in 3-5 kHz; mimics high-band-dominant noise."""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    samples = sum(np.sin(2 * np.pi * f * t) for f in (3000.0, 3500.0, 4000.0, 4500.0))
    return parselmouth.Sound(samples / 4.0, sampling_frequency=sr)


def _white_noise_sound(sr: int = 44_100, duration: float = 1.0, seed: int = 0) -> parselmouth.Sound:
    rng = np.random.default_rng(seed)
    samples = rng.normal(0, 0.5, int(sr * duration))
    return parselmouth.Sound(samples, sampling_frequency=sr)


def test_extract_ltas_measures_white_noise_is_near_zero() -> None:
    """Flat-spectrum noise: alpha ratio and slope should sit near 0."""
    measures = extract_ltas_measures(_white_noise_sound(seed=42))

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.spectral_slope_db_per_oct is not None
    # Tolerances reflect finite-sample variability of one realization.
    assert abs(measures.alpha_ratio_db) < 3.0
    assert abs(measures.spectral_slope_db_per_oct) < 3.0


def test_extract_ltas_measures_low_band_drives_alpha_ratio_negative() -> None:
    """Energy concentrated below 1 kHz: alpha ratio strongly negative."""
    measures = extract_ltas_measures(_low_band_harmonic_sound())

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.alpha_ratio_db < -10.0
    assert measures.spectral_slope_db_per_oct is not None
    assert measures.spectral_slope_db_per_oct < -3.0


def test_extract_ltas_measures_high_band_drives_alpha_ratio_positive() -> None:
    """Energy concentrated above 2 kHz: alpha ratio positive, slope positive."""
    measures = extract_ltas_measures(_high_band_harmonic_sound())

    assert measures is not None
    assert measures.alpha_ratio_db is not None
    assert measures.alpha_ratio_db > 10.0
    assert measures.spectral_slope_db_per_oct is not None
    assert measures.spectral_slope_db_per_oct > 3.0


def test_extract_ltas_measures_hammarberg_sign_flips_with_band() -> None:
    """Low-band-dominant sound has positive Hammarberg; high-band flips it."""
    low = extract_ltas_measures(_low_band_harmonic_sound())
    high = extract_ltas_measures(_high_band_harmonic_sound())

    assert low is not None and low.hammarberg_index_db is not None
    assert high is not None and high.hammarberg_index_db is not None
    assert low.hammarberg_index_db > 10.0
    assert high.hammarberg_index_db < -10.0


def test_extract_ltas_measures_low_sample_rate_caps_high_band_measures() -> None:
    """At 8 kHz Nyquist=4 kHz so the 2-5 kHz band exceeds Nyquist; alpha
    ratio and Hammarberg both go None while the slope still reports."""
    measures = extract_ltas_measures(_white_noise_sound(sr=8_000, duration=1.0, seed=1))

    assert measures is not None
    assert measures.alpha_ratio_db is None
    assert measures.hammarberg_index_db is None
    assert measures.spectral_slope_db_per_oct is not None


def test_extract_ltas_measures_is_idempotent() -> None:
    """Identical synthetic input yields identical measures."""
    sound = _low_band_harmonic_sound()
    a = extract_ltas_measures(sound)
    b = extract_ltas_measures(sound)

    assert a == b


def test_extract_ltas_measures_returns_none_on_praat_error() -> None:
    """A non-Sound argument forces a PraatError; helper degrades to None."""

    class _BoomSound:
        sampling_frequency = 44_100.0

    assert extract_ltas_measures(_BoomSound()) is None  # type: ignore[arg-type]


def test_extract_ltas_measures_slope_returns_none_when_polyfit_yields_nan(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A NaN slope from numpy must short-circuit to None instead of
    propagating a non-finite scalar through to VoiceQualityResult."""
    import vocal_analyzer.engine.voice_quality as vq_module

    monkeypatch.setattr(vq_module.np, "polyfit", lambda *_args, **_kwargs: (float("nan"), 0.0))
    measures = extract_ltas_measures(_white_noise_sound(seed=7))
    assert measures is not None
    assert measures.spectral_slope_db_per_oct is None


def test_ltas_measures_rejects_non_finite_field() -> None:
    """The frozen dataclass enforces finiteness on construction so a
    future producer cannot bypass the invariant."""
    from vocal_analyzer.engine.voice_quality import LtasMeasures

    with pytest.raises(ValueError, match="must be finite"):
        LtasMeasures(
            alpha_ratio_db=float("nan"),
            hammarberg_index_db=None,
            spectral_slope_db_per_oct=None,
        )


def test_extract_ltas_measures_slope_returns_none_below_min_bins(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If the in-band bin count drops below _MIN_SLOPE_BINS the slope
    must short-circuit to None instead of attempting a brittle fit on
    too few samples. Lock the contract so a refactor can't loosen the
    floor without flipping a test."""
    import vocal_analyzer.engine.voice_quality as vq_module

    monkeypatch.setattr(vq_module, "_MIN_SLOPE_BINS", 10_000)
    measures = extract_ltas_measures(_white_noise_sound(seed=11))
    assert measures is not None
    assert measures.spectral_slope_db_per_oct is None


def test_extract_ltas_measures_returns_none_when_to_ltas_raises_praat_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The TypeError path is covered by the bogus-Sound test above; this
    one exercises the matching parselmouth.PraatError arm of the same
    except clause."""
    import vocal_analyzer.engine.voice_quality as vq_module

    def _raise_praat(*_args, **_kwargs) -> None:
        raise parselmouth.PraatError("simulated To Ltas failure")

    monkeypatch.setattr(vq_module.praat, "call", _raise_praat)
    assert extract_ltas_measures(_white_noise_sound(seed=12)) is None


def test_ltas_spectral_slope_pins_reference_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin the LTAS spectral-slope fit to a hand-derived reference value.

    The slope is a least-squares fit of the in-band dB values against
    log2(frequency). Existing tests only exercise the None short-circuits
    (NaN fit, too-few bins); nothing pins the fitted number, so a change to the
    frequency basis (e.g. log10 vs log2) or the sign convention would pass CI.
    Feed 10 known (frequency, dB) bins through a fake praat.call; the slope,
    computed independently via numpy polyfit over log2 frequencies, is -4.51
    dB/octave.
    """
    import vocal_analyzer.engine.voice_quality as vq_module

    freqs = [100.0, 200.0, 400.0, 600.0, 900.0, 1300.0, 1800.0, 2500.0, 3400.0, 4600.0]
    db_values = [-20.0, -23.0, -26.0, -28.0, -31.0, -33.0, -36.0, -39.0, -42.0, -45.0]

    def fake_call(_ltas: object, command: str, *args: object) -> object:
        if command == "Get number of bins":
            return len(freqs)
        if command == "Get frequency from bin number":
            return freqs[int(args[0]) - 1]
        if command == "Get value in bin":
            return db_values[int(args[0]) - 1]
        raise AssertionError(f"unexpected praat command {command!r}")

    monkeypatch.setattr(vq_module.praat, "call", fake_call)

    slope = vq_module._ltas_spectral_slope(object(), nyquist_hz=22_050.0)

    assert slope == pytest.approx(-4.51)
