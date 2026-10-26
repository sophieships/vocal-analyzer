"""Tests for experimental realtime resonance estimates."""

import io
import wave
from itertools import product

import numpy as np
import pytest

from tests.helpers.streaming_audio import deterministic_noise, silence, vowel_like_harmonic
from vocal_analyzer.exercises.library import LIVE_RESONANCE_TOLERANCE_HZ
from vocal_analyzer.realtime import resonance as resonance_module
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.resonance import (
    StreamingResonanceAccumulator,
    estimate_live_resonance,
)


def _stream_resonance(sample_rate_hz: int, duration_s: float = 0.6):
    """Feed a synthetic vowel through the analyzer in ~20 ms wire packets."""
    vowel = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=duration_s,
        formants_hz=(550.0, 1700.0, 2700.0),
    )
    return _streamed_estimates(vowel.samples, sample_rate_hz)


def _streamed_estimates(samples: np.ndarray, sample_rate_hz: int):
    """Feed samples through the analyzer in ~20 ms wire packets; keep each
    packet's resonance estimate that carries a dispersion."""
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )
    hop = round(sample_rate_hz * 0.02)
    estimates = []
    for start in range(0, len(samples), hop):
        for packet in analyzer.accept_samples(
            samples[start : start + hop],
            sample_rate_hz=sample_rate_hz,
            timestamp_s=start / sample_rate_hz,
        ):
            if packet.resonance is not None and packet.resonance.formant_dispersion_hz is not None:
                estimates.append(packet.resonance)
    return estimates


@pytest.mark.parametrize("sample_rate_hz", [48_000, 44_100])
def test_streamed_resonance_is_stable_and_plausible_at_native_rates(sample_rate_hz: int) -> None:
    """A 48 kHz / 44.1 kHz vowel decimates to 16 kHz and yields stable, ordered,
    physically plausible formant estimates — the point of H3's decimation."""
    estimates = _stream_resonance(sample_rate_hz)

    assert len(estimates) >= 10
    for estimate in estimates:
        assert estimate.f1_median_hz is not None
        assert estimate.f2_median_hz is not None
        assert estimate.f3_median_hz is not None
        assert estimate.f1_median_hz < estimate.f2_median_hz < estimate.f3_median_hz
        assert estimate.formant_dispersion_hz is not None
        assert estimate.formant_dispersion_hz > 0
        # F1 of this vowel sits at 550 Hz; the decimated LPC recovers it closely.
        assert estimate.f1_median_hz == pytest.approx(550.0, abs=150.0)

    # Stability: the trailing-window medians of F1 barely move across the take.
    f1_values = [estimate.f1_median_hz for estimate in estimates]
    assert max(f1_values) - min(f1_values) < 120.0


def test_streaming_accumulator_analyzes_each_subframe_only_once(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The whole point of the streaming rewrite: as the 300 ms window slides,
    each new sub-frame is LPC-analyzed exactly once, not the entire window
    re-analyzed every packet (~14 sub-frames, ~13 unchanged)."""
    calls = 0
    real_voiced_frame_formants = resonance_module._voiced_frame_formants

    def _counting(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_voiced_frame_formants(*args, **kwargs)

    accumulator = StreamingResonanceAccumulator(sample_rate_hz=16_000)
    vowel = vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=16_000, duration_s=1.0)

    hop = round(16_000 * 0.02)
    packet_count = 0
    monkeypatch.setattr(resonance_module, "_voiced_frame_formants", _counting)
    for start in range(0, len(vowel.samples), hop):
        chunk = vowel.samples[start : start + hop]
        if chunk.size == 0:
            continue
        accumulator.add_samples(chunk, min_rms=1e-4)
        packet_count += 1

    # One LPC analysis per newly completed 20 ms sub-frame (a couple fewer than
    # the packet count while the first frame warms up) — never packet_count x the
    # ~14 sub-frames a 300 ms window holds, which the old re-scan would have cost.
    assert calls <= packet_count
    assert calls >= packet_count - 3
    assert calls < packet_count * 3  # decisively sub-linear in window frames


def test_live_resonance_returns_ordered_experimental_formants_for_vowel() -> None:
    fixture = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )

    estimate = estimate_live_resonance(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
    )

    assert estimate.confidence == "low"
    assert estimate.reasons == ("experimental", "trailing_window")
    assert estimate.f1_median_hz == pytest.approx(550.0, abs=150.0)
    assert estimate.f2_median_hz is not None
    assert estimate.f3_median_hz is not None
    assert estimate.f1_median_hz < estimate.f2_median_hz < estimate.f3_median_hz
    assert estimate.formant_dispersion_hz is not None
    assert estimate.formant_dispersion_hz > 0


def test_live_resonance_rejects_too_short_unvoiced_and_noisy_windows() -> None:
    short = vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=16_000, duration_s=0.060)
    silent = silence(sample_rate_hz=16_000, duration_s=0.300)
    noisy = deterministic_noise(sample_rate_hz=16_000, duration_s=0.300, amplitude=0.1)

    assert estimate_live_resonance(
        short.samples,
        sample_rate_hz=short.sample_rate_hz,
    ).reasons == ("warming_up",)
    assert (
        estimate_live_resonance(
            silent.samples,
            sample_rate_hz=silent.sample_rate_hz,
        ).confidence
        == "unavailable"
    )
    assert estimate_live_resonance(
        noisy.samples,
        sample_rate_hz=noisy.sample_rate_hz,
    ).reasons == ("insufficient_voiced_frames",)


def test_live_resonance_honors_the_voicing_level_gate() -> None:
    """A quiet but periodic window must not yield formant rows when the shared
    voicing level gate (min_rms) says it is below speech level."""
    quiet = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        formants_hz=(550.0, 1700.0, 2700.0),
    )
    quiet_samples = quiet.samples * 0.002  # scale well below the -50 dBFS gate

    estimate = estimate_live_resonance(
        quiet_samples,
        sample_rate_hz=quiet.sample_rate_hz,
        min_rms=10.0 ** (-50.0 / 20.0),
    )

    assert estimate.confidence == "unavailable"
    assert estimate.formant_dispersion_hz is None

    with pytest.raises(ValueError, match="min_rms"):
        estimate_live_resonance(
            quiet_samples,
            sample_rate_hz=quiet.sample_rate_hz,
            min_rms=-0.5,
        )


def test_live_resonance_rejects_invalid_input() -> None:
    with pytest.raises(ValueError, match="integer"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=True)
    with pytest.raises(ValueError, match="mono"):
        estimate_live_resonance(np.zeros((2, 100)), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="finite"):
        estimate_live_resonance(np.array([0.0, np.nan]), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="formant_ceiling_hz"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=16_000, formant_ceiling_hz=0.0)
    with pytest.raises(ValueError, match="min_voiced_frames"):
        estimate_live_resonance(np.zeros(100), sample_rate_hz=16_000, min_voiced_frames=2.5)


@pytest.mark.parametrize("f0", [80, 95, 100, 120])
def test_shipped_short_frames_produce_low_pitch_resonance(f0):
    fixture = vowel_like_harmonic(f0_hz=f0, duration_s=0.6)
    accumulator = StreamingResonanceAccumulator(sample_rate_hz=16000)
    for start in range(0, len(fixture.samples), 320):
        accumulator.add_samples(fixture.samples[start : start + 320])
    assert accumulator.metrics().formant_dispersion_hz is not None


def _deviations_from_take_median(samples: np.ndarray, sample_rate_hz: int) -> np.ndarray:
    dispersions = np.array(
        [
            estimate.formant_dispersion_hz
            for estimate in _streamed_estimates(samples, sample_rate_hz)
        ]
    )
    return np.abs(dispersions - np.median(dispersions))


def test_live_tolerance_covers_frame_spread_on_synthetic_vowels():
    deviations = np.concatenate(
        [
            _deviations_from_take_median(
                vowel_like_harmonic(f0_hz=f0, duration_s=1, formants_hz=formants).samples,
                16_000,
            )
            for f0 in (80, 95, 130, 180, 210)
            for formants in ((400, 2000, 2800, 3300), (350, 900, 2200, 3200))
        ]
    )
    assert np.percentile(deviations, 90) <= LIVE_RESONANCE_TOLERANCE_HZ


def test_live_tolerance_covers_frame_spread_on_klattwerk_vowels():
    pytest.importorskip("klattwerk")
    from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

    deviations = []
    for f0, dispersion, vowel in product((110, 165, 220), (950, 1050, 1150), "aiu"):
        params = sketch_from_targets(
            {"low": f0, "high": f0},
            {"low": dispersion, "high": dispersion},
            vowel=vowel,
            duration_s=1.5,
        )
        with wave.open(io.BytesIO(render_sketch(params))) as rendered:
            sample_rate_hz = rendered.getframerate()
            pcm = np.frombuffer(rendered.readframes(rendered.getnframes()), dtype="<i2")
        deviations.append(_deviations_from_take_median(pcm / 32768.0, sample_rate_hz))
    assert np.percentile(np.concatenate(deviations), 90) <= LIVE_RESONANCE_TOLERANCE_HZ


def test_live_dispersion_moves_with_pitch_when_formants_are_fixed():
    """Diagnostic for the live snapshot reference (#925): the same estimator does not give the
    same bias at another pitch, so Practice asks for the same vowel at a similar pitch."""
    pytest.importorskip("klattwerk")
    from dataclasses import replace

    from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

    base = sketch_from_targets(
        {"low": 120, "high": 120}, {"low": 1000, "high": 1000}, vowel="u", duration_s=5
    )
    base = replace(base, vowel=None)
    # True dispersion (2343 - 378) / 2 = 982.5 Hz at every pitch.
    assert base.formants_hz[:3] == (378.0, 997.0, 2343.0)
    medians = {}
    for f0 in (110, 180):
        with wave.open(io.BytesIO(render_sketch(replace(base, f0_hz=f0)))) as rendered:
            sample_rate_hz = rendered.getframerate()
            pcm = np.frombuffer(rendered.readframes(rendered.getnframes()), dtype="<i2")
        estimates = _streamed_estimates(pcm / 32768.0, sample_rate_hz)
        medians[f0] = float(np.median([e.formant_dispersion_hz for e in estimates]))
    assert medians == {110: pytest.approx(964.4, abs=0.05), 180: pytest.approx(671.2, abs=0.05)}
