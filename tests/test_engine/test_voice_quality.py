"""Tests for voice-quality feature extraction."""

from __future__ import annotations

import logging

import numpy as np
import parselmouth
import pytest
from parselmouth import praat

from tests.helpers.resonator import reference_resonator_db
from vocal_analyzer.engine import voice_quality
from vocal_analyzer.engine.voice_quality import (
    extract_cpps,
    extract_perturbation_measures,
)
from vocal_analyzer.engine.voice_quality_primitives import (
    _correct_harmonic_amplitude,
    _extract_median_bandwidths,
    _formant_correction_db,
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


def test_extract_cpps_returns_none_on_praat_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """When the Praat cepstral pipeline fails, return None and log a warning."""

    def _boom(*_args: object) -> None:
        raise parselmouth.PraatError("cepstrogram failed")

    monkeypatch.setattr(voice_quality.praat, "call", _boom)
    sound = parselmouth.Sound(np.zeros(16_000), sampling_frequency=16_000)

    with caplog.at_level(logging.WARNING):
        assert extract_cpps(sound) is None
    assert "CPPS extraction failed." in caplog.text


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


# ── chunked CPPS ──────────────────────────────────────────────────────


def _voiced_signal(sample_rate: int, n_samples: int, seed: int = 0) -> parselmouth.Sound:
    """A gliding harmonic voice that stops and starts, over low noise."""
    rng = np.random.default_rng(seed)
    t = np.arange(n_samples) / sample_rate
    f0 = 180 + 40 * np.sin(2 * np.pi * 0.3 * t)
    phase = 2 * np.pi * np.cumsum(f0) / sample_rate
    voice = sum(np.sin(k * phase) / k for k in range(1, 12))
    gate = np.sin(2 * np.pi * 0.5 * t) > 0
    return parselmouth.Sound(
        0.2 * voice * gate + rng.normal(0, 0.01, n_samples), sampling_frequency=sample_rate
    )


def _resample_count_is_odd(sample_rate: int, n_samples: int) -> bool:
    sound = parselmouth.Sound(np.zeros(n_samples), sampling_frequency=sample_rate)
    return sound.resample(10_000, 50).n_samples % 2 == 1


def _samples_near(sample_rate: int, seconds: float, *, odd_resample: bool) -> int:
    """The first sample count from ``seconds`` whose 10 kHz resample has the given parity."""
    n_samples = round(sample_rate * seconds)
    while _resample_count_is_odd(sample_rate, n_samples) != odd_resample:
        n_samples += 1
    return n_samples


def _praat_cepstrogram(sound: parselmouth.Sound) -> parselmouth.Data:
    return praat.call(sound, "To PowerCepstrogram", 60.0, 0.002, 5000.0, 50.0)


def _praat_frame_values(sound: parselmouth.Sound) -> np.ndarray:
    return voice_quality._cpps_frame_values(_praat_cepstrogram(sound))


def _praat_get_cpps(sound: parselmouth.Sound) -> float:
    return praat.call(
        _praat_cepstrogram(sound),
        "Get CPPS",
        True,
        0.01,
        0.001,
        60.0,
        330.0,
        0.05,
        "Parabolic",
        0.001,
        0.0,
        "Exponential decay",
        "Robust",
    )


def _chunked_frame_values(sound: parselmouth.Sound, chunk_frames: int = 300) -> np.ndarray:
    """Chunks of 300 frames (0.6 s) by default, so a few seconds of audio crosses several seams."""
    frame_count, first_time = voice_quality._cpps_frame_grid(sound)
    return voice_quality._chunked_cpps_frame_values(sound, frame_count, first_time, chunk_frames)


@pytest.fixture
def small_cpps_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice_quality, "_CPPS_CHUNK_FRAMES", 300)


def test_cpps_frame_values_average_to_praats_get_cpps() -> None:
    sound = _voiced_signal(16_000, 32_000)

    frame_values = _praat_frame_values(sound)

    assert frame_values.mean() == pytest.approx(_praat_get_cpps(sound), abs=1e-12)


@pytest.mark.parametrize("sample_rate", [10_000, 16_000, 22_050, 44_100, 48_000])
@pytest.mark.parametrize(
    "seconds",
    [0.05, 0.1, 0.1019, 0.102, 1.0, 3.1, 3.10005, 7.4321],
)
def test_cpps_frame_grid_matches_praats_cepstrogram(sample_rate: int, seconds: float) -> None:
    samples = np.zeros(round(sample_rate * seconds))
    sound = parselmouth.Sound(samples, sampling_frequency=sample_rate)
    cepstrogram = _praat_cepstrogram(sound)

    frame_count, first_time = voice_quality._cpps_frame_grid(sound)

    assert frame_count == praat.call(cepstrogram, "Get number of frames")
    assert first_time == praat.call(cepstrogram, "Get time from frame number", 1)


@pytest.mark.parametrize("sample_rate", [16_000, 44_100, 48_000])
@pytest.mark.parametrize("seconds", [2.5, 3.7])
def test_chunked_cpps_matches_whole_recording_frames(sample_rate: int, seconds: float) -> None:
    """Without rounding ties, chunk seams leave every frame as Praat computes it."""
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, seconds, odd_resample=True))

    chunked = _chunked_frame_values(sound)
    whole = _praat_frame_values(sound)

    assert chunked.shape == whole.shape
    assert np.abs(chunked - whole).max() < 1e-9


def test_chunked_cpps_analyses_at_most_one_chunk_and_its_margins_at_a_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sound = _voiced_signal(16_000, _samples_near(16_000, 5.0, odd_resample=True))
    call = voice_quality.praat.call
    analysed: list[int] = []

    def counting_call(*args: object) -> object:
        result = call(*args)
        if args[1] == "To PowerCepstrogram":
            analysed.append(int(call(result, "Get number of frames")))
        return result

    monkeypatch.setattr(voice_quality.praat, "call", counting_call)
    _chunked_frame_values(sound)

    assert len(analysed) == 9
    assert max(analysed) == 300 + 2 * 25


@pytest.mark.parametrize("sample_rate", [16_000, 48_000])
def test_chunked_cpps_resolves_window_ties_the_same_way_in_every_chunk(sample_rate: int) -> None:
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, 3.3, odd_resample=False))

    one_chunk = _chunked_frame_values(sound, chunk_frames=5000)
    many_chunks = _chunked_frame_values(sound)

    assert np.abs(many_chunks - one_chunk).max() < 1e-9


@pytest.mark.parametrize("sample_rate", [16_000, 48_000])
def test_chunked_cpps_mean_stays_within_parity_of_praat_on_window_ties(sample_rate: int) -> None:
    """On tied windows Praat's own choice varies per frame; the mean stays within 0.005 dB."""
    sound = _voiced_signal(sample_rate, _samples_near(sample_rate, 3.3, odd_resample=False))

    chunked = _chunked_frame_values(sound)
    whole = _praat_frame_values(sound)

    assert chunked.shape == whole.shape
    assert abs(chunked.mean() - whole.mean()) <= 0.005


def test_extract_cpps_over_chunks_reports_praats_value(small_cpps_chunks: None) -> None:
    sound = _voiced_signal(16_000, _samples_near(16_000, 3.0, odd_resample=True))

    assert extract_cpps(sound) == round(_praat_get_cpps(sound), 2)


def test_extract_cpps_over_chunks_returns_none_for_silence(small_cpps_chunks: None) -> None:
    sound = parselmouth.Sound(np.zeros(16_000 * 3), sampling_frequency=16_000)

    assert extract_cpps(sound) is None


def test_extract_cpps_reports_praats_value_for_audio_shorter_than_the_window() -> None:
    sound = _voiced_signal(16_000, 800)

    assert extract_cpps(sound) == round(_praat_get_cpps(sound), 2)
