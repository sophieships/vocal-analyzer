"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import logging

import numpy as np
import parselmouth
import pytest

from tests.helpers.resonator import reference_resonator_db
from vocal_analyzer.engine.voice_quality import (
    _extract_per_frame_h1_star_and_rms,
    extract_cpps,
    extract_perturbation_measures,
)
from vocal_analyzer.engine.voice_quality_primitives import (
    _correct_harmonic_amplitude,
    _extract_median_bandwidths,
    _formant_correction_db,
    _peak_amplitude_db_from_fft,
)


@pytest.mark.parametrize("sample_rate", [16000, 22050, 44100, 48000])
@pytest.mark.parametrize("harmonic,formant", [(200, 500), (500, 500), (3000, 3000), (200, 3000)])
@pytest.mark.parametrize("bandwidth", [0.1, 10, 100, 1000])
def test_correction_matches_independent_resonator(sample_rate, harmonic, formant, bandwidth):
    assert _formant_correction_db(harmonic, formant, bandwidth, sample_rate) == pytest.approx(
        reference_resonator_db(harmonic, formant, bandwidth, sample_rate), abs=1e-7
    )


@pytest.mark.parametrize("bandwidth", [0.0, -10.0, float("nan"), float("inf"), None])
def test_formant_correction_db_returns_none_for_bad_bandwidth(
    bandwidth: float | None,
) -> None:
    assert _formant_correction_db(500.0, 600.0, bandwidth, sample_rate_hz=16000.0) is None


def test_formant_correction_db_logs_debug_on_invalid_inputs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG):
        assert _formant_correction_db(500.0, None, None, sample_rate_hz=16000.0) is None
        assert _formant_correction_db(500.0, 600.0, 0.0, sample_rate_hz=16000.0) is None
        assert _formant_correction_db(500.0, 600.0, float("nan"), sample_rate_hz=16000.0) is None

    assert caplog.text.count("Formant correction skipped") == 3


def test_correct_harmonic_amplitude_returns_none_when_a_bandwidth_is_missing() -> None:
    assert (
        _correct_harmonic_amplitude(
            12.0, 500.0, [(500.0, 100.0), (1500.0, None)], sample_rate_hz=16000.0
        )
        is None
    )


def test_correct_harmonic_amplitude_subtracts_all_corrections() -> None:
    corrected = _correct_harmonic_amplitude(
        12.0, 500.0, [(500.0, 100.0), (1500.0, 100.0)], sample_rate_hz=16000.0
    )

    assert corrected == pytest.approx(
        round(
            12
            - reference_resonator_db(500, 500, 100, 16000)
            - reference_resonator_db(500, 1500, 100, 16000),
            2,
        )
    )


def test_correct_harmonic_amplitude_returns_none_for_missing_raw_value() -> None:
    assert (
        _correct_harmonic_amplitude(None, 500.0, [(500.0, 100.0)], sample_rate_hz=16000.0) is None
    )


@pytest.mark.parametrize("raw_db", [float("nan"), float("inf"), float("-inf")])
def test_correct_harmonic_amplitude_returns_none_for_non_finite_raw_db(
    raw_db: float,
) -> None:
    assert (
        _correct_harmonic_amplitude(raw_db, 500.0, [(500.0, 100.0)], sample_rate_hz=16000.0) is None
    )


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

    frames = _extract_per_frame_h1_star_and_rms(
        sound,
        np.full(len(voiced_times), f0),
        voiced_times,
        [(500.0, 100.0), (1500.0, 120.0)],
    )

    h1_star, rms_db = frames.h1_star_db, frames.rms_db
    assert len(h1_star) > 0
    assert len(h1_star) == len(rms_db)
    assert np.all(np.isfinite(h1_star))
    assert np.all(np.isfinite(rms_db))


def test_extract_per_frame_h1_star_and_rms_on_silence() -> None:
    """Silent audio should yield empty arrays."""
    sr = 44_100
    sound = parselmouth.Sound(np.zeros(sr), sampling_frequency=sr)

    frames = _extract_per_frame_h1_star_and_rms(
        sound,
        np.full(3, 200.0),
        np.array([0.1, 0.2, 0.3]),
        [(500.0, 100.0)],
    )

    h1_star, rms_db = frames.h1_star_db, frames.rms_db
    assert len(h1_star) == 0
    assert len(rms_db) == 0


# ── _compute_residual_h1_star ───────────────────────────────────────────


# ── Residual H1* in the extraction pipeline ─────────────────────────────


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


def test_per_frame_glide_uses_own_f0_and_formants(monkeypatch):
    sr = 16000
    times = np.array([0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    f0 = np.array([100.0, 0.0, 200.0, np.nan, 400.0, 600.0])
    t = np.arange(sr) / sr
    sound = parselmouth.Sound(np.sin(2 * np.pi * (100 * t + 250 * t * t)), sampling_frequency=sr)
    targets = []
    pairs_used = []

    def peak(_magnitudes, _frequencies, target, radius):
        targets.append((target, radius))
        return 20.0

    def correct(raw, target, pairs, sample_rate_hz):
        pairs_used.append(pairs)
        return raw

    class Formant:
        def get_value_at_time(self, index, time):
            return 500 * index + time * 100

        def get_bandwidth_at_time(self, index, time):
            return 100 * index + time * 10

    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_spectra._peak_amplitude_db_from_fft", peak
    )
    monkeypatch.setattr(
        "vocal_analyzer.engine.voice_quality_spectra._correct_harmonic_amplitude", correct
    )
    frames = _extract_per_frame_h1_star_and_rms(sound, f0, times, [(500, 100)], formant=Formant())
    assert targets == [(100, 25), (200, 50), (400, 100), (600, 150)]
    assert pairs_used == [[(510, 101)], [(530, 103)], [(550, 105)], [(560, 106)]]
    assert frames.f0_hz.tolist() == [100, 200, 400, 600]
    assert frames.formant_sources == ("frame",) * 4


def test_per_frame_steady_pitch_matches_median_formants():
    sr = 16000
    t = np.arange(sr) / sr
    sound = parselmouth.Sound(np.sin(2 * np.pi * 200 * t), sampling_frequency=sr)
    times = np.arange(0.1, 0.9, 0.1)

    class Formant:
        def get_value_at_time(self, index, time):
            return 500.0

        def get_bandwidth_at_time(self, index, time):
            return 100.0

    median = _extract_per_frame_h1_star_and_rms(
        sound, np.full(len(times), 200), times, [(500, 100)]
    )
    frame = _extract_per_frame_h1_star_and_rms(
        sound, np.full(len(times), 200), times, [(500, 100)], formant=Formant()
    )
    assert frame.h1_star_db == pytest.approx(median.h1_star_db, abs=0.01)
    assert median.formant_sources == ("median",) * len(times)


@pytest.mark.parametrize("sample_rate", [16000, 22050, 44100, 48000])
@pytest.mark.parametrize("frequency,formant,bandwidth", [(500, 500, 10), (200, 500, 1000)])
def test_source_filter_fixture_recovers_source_amplitude(
    sample_rate, frequency, formant, bandwidth
):
    # A periodic source passed through an independently constructed pole filter.
    samples = np.sin(2 * np.pi * frequency * np.arange(sample_rate) / sample_rate)
    spectrum = np.fft.rfft(samples)
    z_inverse = np.exp(-2j * np.pi * np.fft.rfftfreq(sample_rate))
    pole = np.exp((-np.pi * bandwidth + 2j * np.pi * formant) / sample_rate)
    denominator = np.poly([pole, pole.conjugate()]).real
    response = sum(denominator) / np.polynomial.polynomial.polyval(z_inverse, denominator)
    filtered = np.fft.irfft(spectrum * response, n=sample_rate)
    measured = 20 * np.log10(abs(np.fft.rfft(filtered)[frequency]))
    source = 20 * np.log10(abs(spectrum[frequency]))
    assert _correct_harmonic_amplitude(
        measured, frequency, [(formant, bandwidth)], sample_rate
    ) == pytest.approx(source, abs=0.005)
