"""Tests for realtime preview pitch estimation."""

import time

import numpy as np
import pytest

from tests.helpers.streaming_audio import (
    deterministic_noise,
    fricative_like_noise,
    harmonic_complex,
    silence,
    sine_wave,
    vowel_like_harmonic,
)
from vocal_analyzer.realtime.pitch import (
    FRAME_PERIODICITY_VOICED_THRESHOLD,
    PITCH_PREVIEW_SOURCE,
    _clamp_confidence,
    _prefer_prior_lag,
    estimate_f0,
    frame_periodicity_at,
    has_lower_octave_spectral_support,
)


@pytest.mark.parametrize("frequency_hz", [100.0, 180.0, 240.0])
def test_estimates_synthetic_tones_within_tolerance(frequency_hz: float) -> None:
    fixture = sine_wave(
        frequency_hz=frequency_hz,
        sample_rate_hz=16_000,
        duration_s=0.080,
        amplitude=0.5,
    )

    estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(frequency_hz, abs=2.0)
    assert estimate.confidence >= 0.3
    assert estimate.window_duration_s == pytest.approx(0.080)
    assert estimate.source == PITCH_PREVIEW_SOURCE


def test_silence_returns_unvoiced() -> None:
    fixture = silence(sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert estimate.voiced is False
    assert estimate.f0_hz is None
    assert estimate.confidence == 0.0


def test_noise_returns_unvoiced_with_default_threshold() -> None:
    fixture = deterministic_noise(sample_rate_hz=16_000, duration_s=0.080, amplitude=0.1)

    estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert estimate.voiced is False
    assert estimate.f0_hz is None


def test_quiet_periodic_hum_is_gated_by_min_rms() -> None:
    """A fan/air-filter style hum is periodic enough to pass the confidence
    gate, so only the level gate keeps it from reading as voice."""
    # RMS = amplitude / sqrt(2) ~= 1.1e-3 ~= -59 dBFS: a realistic room-noise
    # level that comfortably clears the permissive 1e-4 default.
    hum = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.080,
        amplitude=0.0016,
    )

    permissive = estimate_f0(hum.samples, sample_rate_hz=hum.sample_rate_hz)
    gated = estimate_f0(
        hum.samples,
        sample_rate_hz=hum.sample_rate_hz,
        min_rms=10.0 ** (-50.0 / 20.0),  # the realtime default level gate
    )

    assert permissive.voiced is True  # the failure mode the gate exists for
    assert gated.voiced is False
    assert gated.f0_hz is None


def test_pitch_bounds_are_honored() -> None:
    fixture = sine_wave(frequency_hz=100.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        pitch_floor_hz=140.0,
        pitch_ceiling_hz=400.0,
    )

    assert estimate.voiced is False
    assert estimate.f0_hz is None


def test_true_pitch_just_below_the_floor_is_unvoiced_not_clamped_to_it() -> None:
    """A voice just under the floor leaves its period peak outside the search
    range and only the peak's rising flank at the range edge inside. The flank
    is tall (the peak is near) but it is not a period: reporting it reads the
    voice exactly AT the floor, at high confidence, for as long as the voice
    holds. main rejected these frames by accident (the parabola extrapolated
    the edge lag out of range); the edge flank must be rejected on purpose."""
    fixture = sine_wave(frequency_hz=95.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        pitch_floor_hz=100.0,
        pitch_ceiling_hz=300.0,
    )

    assert estimate.voiced is False
    assert estimate.f0_hz is None


def test_true_pitch_just_above_the_ceiling_is_unvoiced_not_clamped_to_it() -> None:
    """The mirror edge: a voice just over the ceiling reads exactly AT the
    ceiling (16000/250 divides evenly, so the edge lag IS 250.0 and the range
    check cannot save it). Custom bounds come from user settings, so this
    clamp contaminated gauges, tallies, and saved summaries."""
    fixture = vowel_like_harmonic(f0_hz=260.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        pitch_floor_hz=150.0,
        pitch_ceiling_hz=250.0,
    )

    assert estimate.voiced is False
    assert estimate.f0_hz is None


def test_pitch_just_inside_a_bound_stays_voiced() -> None:
    """A voice near — but inside — the ceiling keeps its period peak in range:
    the edge rejection must only swallow flanks, never a real near-bound
    voice. (A voice at EXACTLY the bound is not pinned here: sub-lag parabolic
    refinement legitimately flickers it across the inclusive range check by
    fractions of a Hz, on main exactly as on this branch.)"""
    fixture = sine_wave(frequency_hz=245.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        pitch_floor_hz=150.0,
        pitch_ceiling_hz=250.0,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(245.0, abs=2.0)


def test_rejects_invalid_input() -> None:
    with pytest.raises(ValueError, match="pitch_floor"):
        estimate_f0(np.zeros(100), sample_rate_hz=16_000, pitch_floor_hz=600, pitch_ceiling_hz=75)
    with pytest.raises(ValueError, match="mono"):
        estimate_f0(np.zeros((2, 100)), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="finite"):
        estimate_f0(np.array([0.0, np.nan]), sample_rate_hz=16_000)
    with pytest.raises(ValueError, match="finite"):
        estimate_f0(np.zeros(100), sample_rate_hz=16_000, pitch_floor_hz=np.nan)
    with pytest.raises(ValueError, match="min_rms"):
        estimate_f0(np.zeros(100), sample_rate_hz=16_000, min_rms=-1.0)


# A voice-like frame whose 2nd harmonic dwarfs the fundamental — the spectral
# shape (voicing onsets, some vowel transitions) that makes the global
# autocorrelation peak sit at HALF the true period, doubling the estimate.
def _octave_flip_frame(frequency_hz: float = 170.0):
    return harmonic_complex(frequency_hz=frequency_hz, amplitudes=(0.05, 0.8))


def test_dominant_second_harmonic_doubles_without_a_prior() -> None:
    """Pin the failure mode the continuity prior exists for: estimated in
    isolation, this frame reads an octave HIGH. If a future estimator change
    makes this pass at ~170 unaided, the prior (and this file's tests for it)
    can be simplified away."""
    fixture = _octave_flip_frame()

    estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(340.0, abs=4.0)


def test_continuity_prior_undoes_an_octave_flip() -> None:
    """The same frame with the previous frame's period available locks back to
    the true fundamental instead of spiking an octave for the frame."""
    fixture = _octave_flip_frame()

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        previous_f0_hz=168.0,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(170.0, abs=4.0)


def test_continuity_prior_does_not_drag_a_genuine_pitch_change() -> None:
    """A real jump to a new pitch leaves no local maximum inside the prior's
    lag window (only the flanks of peaks outside it), so the prior stands
    down and the new period's peak wins."""
    fixture = sine_wave(frequency_hz=240.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        previous_f0_hz=170.0,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(240.0, abs=4.0)


def test_continuity_prior_never_reads_a_peak_flank_as_a_period() -> None:
    """A genuine drop to a pitch just below the prior window puts the true
    peak outside the window and only its rising flank inside. The flank must
    not pass as a near-tie 'peak' — before the local-maximum constraint this
    read ~123 Hz from a parabola extrapolated off the window edge."""
    fixture = sine_wave(frequency_hz=130.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        previous_f0_hz=170.0,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(130.0, abs=2.0)


def test_a_stale_doubled_prior_escapes_on_a_strong_fundamental() -> None:
    """If the prior itself is a doubled reading, the next strong-fundamental
    frame must break free (the prior neighbourhood's peak is weak there), not
    lock the estimator into the wrong octave."""
    fixture = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15))

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        previous_f0_hz=340.0,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(170.0, abs=4.0)


def test_prior_override_flag_reports_when_the_prior_displaced_the_signal() -> None:
    """Streaming callers bound how long the prior may keep out-voting the
    signal, so the estimate must say on which frames that happened: True
    exactly when the prior displaced the frame's own strongest period."""
    flip = _octave_flip_frame()
    steady = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.080)

    overridden = estimate_f0(flip.samples, sample_rate_hz=flip.sample_rate_hz, previous_f0_hz=168.0)
    free = estimate_f0(flip.samples, sample_rate_hz=flip.sample_rate_hz)
    agreeing = estimate_f0(
        steady.samples, sample_rate_hz=steady.sample_rate_hz, previous_f0_hz=168.0
    )
    stood_down = estimate_f0(
        sine_wave(frequency_hz=240.0, sample_rate_hz=16_000, duration_s=0.080).samples,
        sample_rate_hz=16_000,
        previous_f0_hz=170.0,
    )

    assert overridden.prior_override is True
    assert free.prior_override is False
    assert agreeing.prior_override is False
    assert stood_down.prior_override is False


def test_odd_harmonic_evidence_separates_dominant_h2_from_a_noisy_upper_note() -> None:
    """The release-time spectral check must recognize a weak true
    fundamental without turning into a general lower-octave bias."""
    dominant_h2 = harmonic_complex(
        frequency_hz=170.0,
        amplitudes=(0.05, 0.8),
        duration_s=0.080,
    )
    upper = sine_wave(
        frequency_hz=340.0,
        sample_rate_hz=16_000,
        duration_s=0.080,
        amplitude=0.8,
    )
    noise = deterministic_noise(
        sample_rate_hz=16_000,
        duration_s=0.080,
        amplitude=0.1,
    )

    assert has_lower_octave_spectral_support(
        dominant_h2.samples,
        sample_rate_hz=dominant_h2.sample_rate_hz,
        lower_f0_hz=170.0,
    )
    assert not has_lower_octave_spectral_support(
        upper.samples + noise.samples,
        sample_rate_hz=upper.sample_rate_hz,
        lower_f0_hz=170.0,
    )


def test_lower_octave_spectral_check_stays_within_packet_budget() -> None:
    fixture = harmonic_complex(
        frequency_hz=170.0,
        amplitudes=(0.05, 0.8),
        duration_s=0.080,
    )
    timings = []
    for _ in range(50):
        start = time.perf_counter()
        has_lower_octave_spectral_support(
            fixture.samples,
            sample_rate_hz=fixture.sample_rate_hz,
            lower_f0_hz=170.0,
        )
        timings.append((time.perf_counter() - start) * 1000)

    # Same uncontended-cost guard as the estimator timing tests below. The
    # disputed path must remain well inside the 20 ms packet cadence.
    assert min(timings) < 5.0


def test_prior_window_peak_below_the_confidence_floor_stands_down() -> None:
    """A sub-threshold ripple near the prior period must not displace the
    signal's own winner: the prior candidate has to clear min_confidence like
    any voiced estimate would. Here the prior-window peak (0.28) passes the
    75% near-tie against a weak global max (0.35) — only the confidence floor
    stands between it and a bogus override, and a companion call with the
    floor lowered proves the near-tie alone WOULD have overridden."""
    normalized = np.full(200, 0.05)
    normalized[39:42] = (0.30, 0.35, 0.30)  # global winner: a weak real peak
    normalized[79:82] = (0.20, 0.28, 0.20)  # prior-window ripple under the floor

    gated = _prefer_prior_lag(
        normalized, 40, prior_lag=80.0, min_lag=20, max_lag=180, min_confidence=0.30
    )
    permissive = _prefer_prior_lag(
        normalized, 40, prior_lag=80.0, min_lag=20, max_lag=180, min_confidence=0.20
    )

    assert gated == 40  # the floor stands the prior down
    assert permissive == 80  # ...and is the ONLY thing that did


@pytest.mark.parametrize("previous_f0_hz", [float("nan"), float("inf"), 0.0, -50.0])
def test_degenerate_priors_are_ignored(previous_f0_hz: float) -> None:
    """A non-finite or non-positive prior estimates the frame in isolation
    rather than raising or skewing the search."""
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.080)

    estimate = estimate_f0(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        previous_f0_hz=previous_f0_hz,
    )

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(180.0, abs=2.0)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (1.7, 1.0),  # above the [0, 1] confidence range clamps down to 1.0
        (-0.4, 0.0),  # below the range clamps up to 0.0
        (0.0, 0.0),  # exact lower bound is preserved
        (1.0, 1.0),  # exact upper bound is preserved
        (0.42, 0.42),  # an in-range value passes through unchanged
        (float("nan"), 0.0),  # non-finite confidence reads as no confidence
        (float("inf"), 0.0),
        (float("-inf"), 0.0),
    ],
)
def test_confidence_clamp_keeps_values_in_unit_range(
    raw: float,
    expected: float,
) -> None:
    assert _clamp_confidence(raw) == pytest.approx(expected)


def test_estimator_confidence_never_escapes_unit_range() -> None:
    """The public estimate always reports a clamped [0, 1] confidence."""
    for fixture in (
        sine_wave(sample_rate_hz=16_000, duration_s=0.080),
        silence(sample_rate_hz=16_000, duration_s=0.080),
        deterministic_noise(sample_rate_hz=16_000, duration_s=0.080),
    ):
        estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)
        assert 0.0 <= estimate.confidence <= 1.0


def test_pitch_runtime_records_p50_p95_under_budget() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.080)
    timings = []
    for _ in range(50):
        start = time.perf_counter()
        estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)
        timings.append((time.perf_counter() - start) * 1000)

    # Load-robust regression guard for the 20-80 ms browser frame cadence. Under
    # the oversubscribed parallel suite (-n auto) the p95/max are dominated by
    # scheduler preemption, not our code (an isolated run already shows a ~190 ms
    # max against a ~0.1 ms floor), which made the historical p95 bound flake.
    # The *minimum* over many iterations is the true uncontended compute cost and
    # is immune to that tail; a genuine algorithmic regression raises even the
    # best case well past the 5 ms cadence budget.
    assert min(timings) < 5.0


def test_pitch_runtime_stays_bounded_for_browser_sample_rates() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=48_000, duration_s=0.080)
    timings = []
    for _ in range(50):
        start = time.perf_counter()
        estimate = estimate_f0(fixture.samples, sample_rate_hz=fixture.sample_rate_hz)
        timings.append((time.perf_counter() - start) * 1000)

    assert estimate.voiced is True
    assert estimate.f0_hz == pytest.approx(180.0, abs=2.0)
    assert 0.0 <= estimate.confidence <= 1.0
    # Load-robust regression guard; see the p50/p95 test above for why we assert
    # the minimum (uncontended) runtime rather than a percentile: under -n auto
    # the tail is scheduler noise (this bound flaked at 51.8 ms under load) while
    # min stays ~0.13 ms. A real regression still trips the 5 ms cadence budget.
    assert min(timings) < 5.0


@pytest.mark.parametrize("f0_hz", [85.0, 180.0, 340.0])
def test_frame_periodicity_separates_voiced_from_frication(f0_hz: float) -> None:
    """The targeted single-lag check must stay decisive on a 25 ms frame even
    at 85 Hz, whose period fits only ~2 times — the case where a blind voicing
    detector (and estimate_f0 itself) reads unvoiced."""
    sample_rate_hz = 44_100
    duration_s = 0.025
    voiced = vowel_like_harmonic(
        f0_hz=f0_hz, sample_rate_hz=sample_rate_hz, duration_s=duration_s
    ).samples
    frication = fricative_like_noise(
        sample_rate_hz=sample_rate_hz, duration_s=duration_s, amplitude=0.4
    ).samples

    voiced_r = frame_periodicity_at(voiced, sample_rate_hz=sample_rate_hz, f0_hz=f0_hz)
    frication_r = frame_periodicity_at(frication, sample_rate_hz=sample_rate_hz, f0_hz=f0_hz)

    assert voiced_r >= FRAME_PERIODICITY_VOICED_THRESHOLD
    assert frication_r < FRAME_PERIODICITY_VOICED_THRESHOLD


def test_frame_periodicity_is_zero_when_the_frame_cannot_hold_one_period() -> None:
    short = vowel_like_harmonic(f0_hz=180.0, sample_rate_hz=44_100, duration_s=0.004).samples
    assert frame_periodicity_at(short, sample_rate_hz=44_100, f0_hz=60.0) == 0.0
    assert frame_periodicity_at(short, sample_rate_hz=44_100, f0_hz=float("inf")) == 0.0


@pytest.mark.parametrize("frequency_hz", [95, 100, 120])
@pytest.mark.parametrize("phase", np.linspace(0, 2 * np.pi, 5, endpoint=False))
@pytest.mark.parametrize("shape", ["sawtooth", "pulse"])
def test_short_low_pitch_frames_select_period_peak(frequency_hz, phase, shape):
    """A 30 ms frame holds enough periods at these pitches for the period peak
    to clear the confidence floor, so the only thing that could reject them is
    a boundary flank outranking that peak (#530). At 75-80 Hz the same window
    holds under 2.5 periods and the tapered correlation at that lag falls below
    the confidence floor on its own, which stays an honest rejection."""
    t = np.arange(480) / 16_000
    samples = sum(
        np.sin(h * (2 * np.pi * frequency_hz * t + phase)) / (h if shape == "sawtooth" else h * h)
        for h in range(1, 20)
    )
    estimate = estimate_f0(samples, sample_rate_hz=16_000)
    assert estimate.voiced
    assert estimate.f0_hz == pytest.approx(frequency_hz, abs=6)


def test_short_sine_and_out_of_range_periods():
    t = np.arange(480) / 16_000
    estimate = estimate_f0(np.sin(2 * np.pi * 100 * t), sample_rate_hz=16_000)
    assert estimate.voiced
    assert estimate.f0_hz == pytest.approx(100, abs=5)
    for frequency in (60, 650, 800):
        assert not estimate_f0(np.sin(2 * np.pi * frequency * t), sample_rate_hz=16_000).voiced
    assert not estimate_f0(np.random.default_rng(42).normal(size=480), sample_rate_hz=16_000).voiced


def test_short_frame_just_below_the_pitch_floor_is_unvoiced():
    fixture = sine_wave(frequency_hz=74.9, sample_rate_hz=16_000, duration_s=0.030)
    assert not estimate_f0(fixture.samples, sample_rate_hz=16_000).voiced
