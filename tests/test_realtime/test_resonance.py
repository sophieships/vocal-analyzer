"""Tests for experimental realtime resonance estimates."""

import io
import wave
from itertools import product

import numpy as np
import pytest

from tests.helpers.streaming_audio import deterministic_noise, silence, vowel_like_harmonic
from vocal_analyzer.exercises.library import LIVE_RESONANCE_TOLERANCE_HZ
from vocal_analyzer.realtime import formant_peaks
from vocal_analyzer.realtime import resonance as resonance_module
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.formant_peaks import (
    NARROW_PEAK_FILTER,
    SHIPPED_PEAK_FILTER,
    PeakFilter,
    inspect_frame_formants,
)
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


def _streamed_estimates(
    samples: np.ndarray, sample_rate_hz: int, peak_filter: PeakFilter = SHIPPED_PEAK_FILTER
):
    """Feed samples through the analyzer in ~20 ms wire packets; keep each
    packet's resonance estimate that carries a dispersion."""
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )
    analyzer._resonance.peak_filter = peak_filter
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
    """Diagnostic for the live snapshot reference (#925): the shipped filter does not give the
    same bias at another pitch, so Practice asks for the same vowel at a similar pitch. The
    values pin the shipped filter's known behaviour; they are not the desired reading, which
    is 982.5 Hz at every pitch (the narrow filter's test below)."""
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


# The handoff's Case A (2026-11-05): pattern B of the within-take grid at 180 Hz, and the
# same peaks raised 5 %. The configured F1-F3 spacing goes 925 -> 971.25 Hz.
_CASE_A_PEAKS = (350.0, 900.0, 2200.0, 3200.0)


def _case_a_take(scale: float):
    return vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=2.0,
        formants_hz=tuple(peak * scale for peak in _CASE_A_PEAKS),
        amplitude=0.5,
        bandwidth_hz=180.0,
    )


def _take_medians(samples: np.ndarray, peak_filter: PeakFilter) -> tuple[float, float]:
    """Feed a 16 kHz take to the bare accumulator in 20 ms packets behind the -50 dBFS gate
    and median the readings whose packet ends at 0.5 s or later: (dispersion, F3)."""
    accumulator = StreamingResonanceAccumulator(sample_rate_hz=16_000, peak_filter=peak_filter)
    dispersions, f3s = [], []
    for start in range(0, len(samples), 320):
        accumulator.add_samples(samples[start : start + 320], min_rms=10 ** (-50 / 20))
        estimate = accumulator.metrics()
        if (start + 320) / 16_000 < 0.5 or estimate.formant_dispersion_hz is None:
            continue
        dispersions.append(estimate.formant_dispersion_hz)
        f3s.append(estimate.f3_median_hz)
    return float(np.median(dispersions)), float(np.median(f3s))


def test_pole_bandwidth_is_the_poles_minus_3_db_width():
    """The peak filter's bandwidth unit is the pole's -3 dB width: sweep a two-pole resonator's
    power response and read the width off the curve. For r = 0.98 at 16 kHz the width is
    -16000 ln(0.98) / pi = 102.9 Hz; the old code reported half of that."""
    rate = 16_000
    root = 0.98 * np.exp(2j * np.pi * 1_000.0 / rate)
    hz = np.linspace(800.0, 1_200.0, 400_001)
    z = np.exp(-2j * np.pi * hz / rate)
    power = 1.0 / np.abs((1 - root * z) * (1 - np.conj(root) * z)) ** 2
    above_half_power = hz[power >= power.max() / 2]
    measured = above_half_power[-1] - above_half_power[0]

    assert measured == pytest.approx(102.9, abs=1.5)
    assert formant_peaks._pole_bandwidth_hz(root, rate) == pytest.approx(measured, abs=1.5)


def test_peak_filter_bounds_are_strict_in_pole_bandwidth():
    """The shipped bounds are 80 and 2400 Hz of pole bandwidth (the old 40..1200 half-widths),
    strict at both ends; the frequency floor and the ceiling are strict too."""
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 80.0, 5_500.0) == "bandwidth_below_floor"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 80.01, 5_500.0) == "accepted"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 2_399.9, 5_500.0) == "accepted"
    assert SHIPPED_PEAK_FILTER.verdict(1_000.0, 2_400.0, 5_500.0) == "bandwidth_above_cap"
    assert SHIPPED_PEAK_FILTER.verdict(90.0, 500.0, 5_500.0) == "below_frequency_floor"
    assert SHIPPED_PEAK_FILTER.verdict(5_500.0, 500.0, 5_500.0) == "above_formant_ceiling"
    assert NARROW_PEAK_FILTER.verdict(1_000.0, 0.5, 5_500.0) == "accepted"
    assert NARROW_PEAK_FILTER.verdict(1_000.0, 800.0, 5_500.0) == "bandwidth_above_cap"
    with pytest.raises(ValueError, match="max_bandwidth_hz"):
        PeakFilter("inverted", min_bandwidth_hz=100.0, max_bandwidth_hz=100.0)


def test_shipped_filter_rejects_the_narrow_pole_at_the_configured_third_peak():
    """Case A, the frame at 0.5 s: the pole at the configured 2200 Hz peak is fitted 58 Hz
    wide, under the shipped 80 Hz floor, so the shipped pick slides F3 up to the next
    accepted pole near 3106 Hz. The narrow filter keeps it and reads F3 at 2189 Hz."""
    samples = _case_a_take(1.0).samples
    frame = samples[8_000 : 8_000 + 480]

    shipped = inspect_frame_formants(
        frame, sample_rate_hz=16_000, min_rms=10 ** (-50 / 20), peak_filter=SHIPPED_PEAK_FILTER
    )
    narrow = inspect_frame_formants(
        frame, sample_rate_hz=16_000, min_rms=10 ** (-50 / 20), peak_filter=NARROW_PEAK_FILTER
    )

    assert shipped.voiced and shipped.lpc_order == 18 and shipped.frame_samples == 480
    third_peak = min(shipped.candidates, key=lambda c: abs(c.frequency_hz - 2_200.0))
    assert third_peak.frequency_hz == pytest.approx(2_188.8, abs=0.1)
    assert third_peak.bandwidth_hz == pytest.approx(58.4, abs=0.1)
    assert third_peak.verdict == "bandwidth_below_floor"
    assert shipped.outcome == "formants"
    assert shipped.formants_hz == pytest.approx((368.5, 944.1, 3_106.3), abs=0.1)

    assert [c.frequency_hz for c in narrow.candidates] == [
        c.frequency_hz for c in shipped.candidates
    ]
    assert min(narrow.candidates, key=lambda c: abs(c.frequency_hz - 2_200.0)).verdict == "accepted"
    assert narrow.formants_hz == pytest.approx((368.5, 944.1, 2_188.8), abs=0.1)


def test_narrow_filter_follows_a_formant_shift_the_shipped_filter_reverses():
    """Case A over the whole take: raising every configured peak 5 % moves the configured
    spacing from 925 to 971.25 Hz. The shipped reading falls (its F3 is a wrong, broader
    pole in both takes); the narrow reading rises by about the configured 46 Hz and stays
    within 20 Hz of the configured spacing. The shipped values pin unchanged behaviour."""
    takes = [_case_a_take(scale).samples for scale in (1.0, 1.05)]
    shipped = [_take_medians(take, SHIPPED_PEAK_FILTER) for take in takes]
    narrow = [_take_medians(take, NARROW_PEAK_FILTER) for take in takes]

    assert [d for d, _f3 in shipped] == pytest.approx([1_352.0, 1_104.6], abs=0.1)
    assert [f3 for _d, f3 in shipped] == pytest.approx([3_072.6, 2_585.8], abs=0.1)
    assert narrow[0][0] == pytest.approx(925.0, abs=20.0)
    assert narrow[1][0] == pytest.approx(971.25, abs=20.0)
    assert narrow[1][0] - narrow[0][0] == pytest.approx(46.25, abs=10.0)
    assert [f3 for _d, f3 in narrow] == pytest.approx([2_200.0, 2_310.0], abs=20.0)


def test_frame_diagnostics_name_why_a_frame_gave_no_formants():
    silent = silence(sample_rate_hz=16_000, duration_s=0.030).samples
    noisy = deterministic_noise(sample_rate_hz=16_000, duration_s=0.030, amplitude=0.1).samples

    quiet = inspect_frame_formants(silent, sample_rate_hz=16_000)
    assert quiet.outcome == "below_level"
    assert quiet.candidates == () and quiet.formants_hz is None and quiet.lpc_order == 0

    unvoiced = inspect_frame_formants(noisy, sample_rate_hz=16_000)
    assert unvoiced.outcome == "unvoiced" and not unvoiced.voiced
    assert unvoiced.formants_hz is None
    # The poles are still listed, so a missing estimate can be told from a wrong one.
    assert len(unvoiced.candidates) >= 3
    assert all(c.frequency_hz > 0 for c in unvoiced.candidates)


def test_narrow_filter_holds_dispersion_across_pitch_when_formants_are_fixed():
    """The #925 case under the experimental narrow filter: the configured spacing is 982.5 Hz
    at every pitch, and the reading stays within 30 Hz of it from 110 to 215 Hz, where the
    shipped filter swings 293 Hz (its test above). 30 Hz is under the 46 Hz configured step of
    the Case A pair and a tenth of that swing; it is a diagnostic bound, not a calibration."""
    pytest.importorskip("klattwerk")
    from dataclasses import replace

    from vocal_analyzer.synthesis import render_sketch, sketch_from_targets

    base = replace(
        sketch_from_targets(
            {"low": 120, "high": 120}, {"low": 1000, "high": 1000}, vowel="u", duration_s=5
        ),
        vowel=None,
    )
    assert base.formants_hz[:3] == (378.0, 997.0, 2343.0)
    medians = {}
    for f0 in (110, 145, 180, 215):
        with wave.open(io.BytesIO(render_sketch(replace(base, f0_hz=f0)))) as rendered:
            sample_rate_hz = rendered.getframerate()
            pcm = np.frombuffer(rendered.readframes(rendered.getnframes()), dtype="<i2")
        medians[f0] = float(
            np.median(
                [
                    e.formant_dispersion_hz
                    for e in _streamed_estimates(pcm / 32768.0, sample_rate_hz, NARROW_PEAK_FILTER)
                ]
            )
        )
    assert medians == pytest.approx({110: 982.5, 145: 982.5, 180: 982.5, 215: 982.5}, abs=30.0)
