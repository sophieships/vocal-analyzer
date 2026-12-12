"""Pitch ambiguity, octave changes and exercise scoring in the live analyzer."""

from __future__ import annotations

import numpy as np
import pytest

from tests.helpers.exercises import exercises_by_id
from tests.helpers.streaming_audio import (
    harmonic_complex,
    silence,
    sine_wave,
)
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


def _exercise():
    return exercises_by_id()["constant-pitch"]


@pytest.mark.parametrize(("decay_s", "latest_upper_s"), [(0.2, 0.46)])
def test_reverberant_lower_tail_cannot_extend_the_old_octave_display_hold(
    decay_s: float,
    latest_upper_s: float,
) -> None:
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    duration_s = 0.800
    times = np.arange(round(16_000 * duration_s)) / 16_000
    upper = 0.5 * np.sin(2.0 * np.pi * 340.0 * times)
    lower_tail = 0.1 * np.exp(-times / decay_s) * np.sin(2.0 * np.pi * 170.0 * times)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        upper + lower_tail,
        sample_rate_hz=16_000,
        timestamp_s=before.duration_s,
    )

    upper_readings = [
        packet
        for packet in packets
        if packet.frame.f0_hz is not None and packet.frame.f0_hz >= 250.0
    ]
    assert upper_readings
    # The free estimator may itself prefer the audible lower tail before the
    # continuity disagreement begins. Once it does begin, no more than five
    # old-octave override frames may display before the free upper reading;
    # spectral conflict cannot restart that budget.
    ambiguous_old = [
        packet
        for packet in packets
        if packet.frame.f0_hz is not None
        and packet.frame.f0_hz < 250.0
        and "pitch_ambiguous" in packet.frame.reasons
    ]
    assert len(ambiguous_old) <= 5
    assert upper_readings[0].frame.timestamp_s <= latest_upper_s
    assert not any(
        packet.frame.timestamp_s > upper_readings[0].frame.timestamp_s
        and packet.frame.f0_hz is not None
        and packet.frame.f0_hz < 250.0
        for packet in packets
    )


def test_streaming_pitch_prior_releases_on_a_genuine_octave_jump() -> None:
    """A genuine jump UP an octave leaves a real autocorrelation peak at the
    old period (twice the new one), so per-frame the near-tie would hold the
    old reading forever — the wedge PITCH_PRIOR_MAX_OVERRIDE_S exists to
    break. After the hold budget the prior is released and the estimate must
    snap to the voice, not stay at the seeded octave until a phrase boundary."""
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    after = sine_wave(frequency_hz=340.0, sample_rate_hz=16_000, duration_s=0.400)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(after.samples, sample_rate_hz=16_000, timestamp_s=0.200)

    voiced = [
        (p.frame.timestamp_s, p.frame.f0_hz)
        for p in packets
        if p.frame.voiced and p.frame.f0_hz is not None
    ]
    assert voiced, "expected voiced frames after the jump"
    # Budget: ~80 ms for the analysis window to clear the old audio, then the
    # 100 ms override hold. Everything past 200 ms into the new note must
    # read the new octave — and stay there.
    settled = [f0 for ts, f0 in voiced if ts >= 0.400]
    assert settled, "expected frames past the release budget"
    assert all(f0 == pytest.approx(340.0, abs=8.0) for f0 in settled), voiced


@pytest.mark.parametrize("seed", [0, 616])
def test_noisy_genuine_octave_jump_never_scores_an_old_octave(seed: int) -> None:
    """Broadband energy may imitate a weak lower fundamental, but any
    continuity-held old-octave reading must remain explicitly unscoreable."""
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    upper = sine_wave(
        frequency_hz=340.0,
        sample_rate_hz=16_000,
        duration_s=0.400,
        amplitude=0.5,
    )
    noise = np.random.default_rng(seed).normal(0.0, 0.03, len(upper.samples))
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
            exercise=_exercise(),
        )
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        upper.samples + noise,
        sample_rate_hz=16_000,
        timestamp_s=before.duration_s,
    )

    old_octave = [
        packet
        for packet in packets
        if packet.frame.timestamp_s >= 0.300
        and packet.frame.f0_hz is not None
        and packet.frame.f0_hz < 250.0
    ]
    assert all(
        "pitch_ambiguous" in packet.frame.reasons
        and packet.exercise is not None
        and packet.exercise.observed_value is None
        and "pitch_ambiguous" in packet.exercise.reasons
        for packet in old_octave
    )
    assert packets[-1].frame.f0_hz == pytest.approx(340.0, abs=8.0)


def test_streaming_pitch_follows_a_smooth_octave_glide_without_lower_bias() -> None:
    sample_rate_hz = 16_000
    duration_s = 0.800
    times = np.arange(round(sample_rate_hz * duration_s)) / sample_rate_hz
    frequencies = 144.0 + (288.0 - 144.0) * times / duration_s
    phase = 2.0 * np.pi * np.cumsum(frequencies) / sample_rate_hz
    samples = 0.5 * np.sin(phase)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=("levels", "pitch"))
    )

    packets = analyzer.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0)

    assert not any("pitch_ambiguous" in packet.frame.reasons for packet in packets)
    final_f0 = packets[-1].frame.f0_hz
    assert final_f0 == pytest.approx(281.0, abs=8.0)


def test_streaming_pitch_marks_octave_jump_overrides_unscored() -> None:
    """A deliberate octave jump may be held for display continuity, but the
    old-octave guesses must be explicit and absent from exercise scoring."""
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    after = sine_wave(frequency_hz=340.0, sample_rate_hz=16_000, duration_s=0.400)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
            exercise=_exercise(),
        )
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        after.samples,
        sample_rate_hz=16_000,
        timestamp_s=before.duration_s,
    )

    ambiguous = [packet for packet in packets if "pitch_ambiguous" in packet.frame.reasons]
    assert len(ambiguous) == 5
    voiced_ambiguous = [packet for packet in ambiguous if packet.frame.voiced]
    assert len(voiced_ambiguous) == len(ambiguous)
    assert all(packet.frame.f0_hz == pytest.approx(170.0, abs=6.0) for packet in voiced_ambiguous)
    assert all(packet.exercise is not None for packet in ambiguous)
    assert all(packet.exercise.observed_value is None for packet in ambiguous if packet.exercise)
    assert all(
        "pitch_ambiguous" in packet.exercise.reasons for packet in ambiguous if packet.exercise
    )

    released = packets[8]
    assert "pitch_ambiguous" not in released.frame.reasons
    assert released.frame.f0_hz == pytest.approx(340.0, abs=8.0)
    assert released.exercise is not None
    assert released.exercise.observed_value == pytest.approx(340.0, abs=8.0)


def test_streaming_pitch_prior_survives_a_within_phrase_pause() -> None:
    """The survival side of PITCH_PRIOR_MAX_SILENCE_S (the expiry side is
    pinned below): a plosive-scale pause — long enough to yield genuinely
    unvoiced packets, far under the 300 ms phrase boundary — must NOT drop
    the prior, or the very onset flips the prior exists for (onsets follow
    pauses) read an octave high again. A regression that clears the prior on
    the first unvoiced packet reads ~341 on the first voiced frame here."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    pause = silence(sample_rate_hz=16_000, duration_s=0.090)
    flipped = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.160)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    frames: list[tuple[bool, float | None]] = []
    timestamp = 0.0
    for fixture in (strong, pause, flipped):
        for packet in analyzer.accept_samples(
            fixture.samples, sample_rate_hz=16_000, timestamp_s=timestamp
        ):
            frames.append((packet.frame.voiced, packet.frame.f0_hz))
        timestamp += fixture.duration_s

    unvoiced_indices = [i for i, (voiced, _) in enumerate(frames) if not voiced]
    # The pause must actually register as unvoiced packets, or this test would
    # silently stop exercising survival (the 80 ms window smears short gaps).
    assert unvoiced_indices, "expected the pause to yield unvoiced packets"
    after_pause = [f0 for voiced, f0 in frames[unvoiced_indices[-1] + 1 :] if voiced and f0]
    assert len(after_pause) >= 3
    # The onset flip frames right after the pause hold the fundamental. (The
    # stretch may legitimately release to the octave later — the 160 ms flip
    # outlasts the override budget — so only the onset is pinned.)
    assert all(f0 == pytest.approx(170.0, abs=6.0) for f0 in after_pause[:3]), after_pause


def test_streaming_pitch_override_streak_resets_between_transients() -> None:
    """The override budget counts CONSECUTIVE disagreement, not lifetime
    disagreement: a clean frame resets the streak. Without the reset, two
    separate flip transients pool their override time, the second crosses the
    budget mid-transient, and the gauge spikes an octave — intermittently,
    worst in long sessions (the regression reads ~6 octave frames here)."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    flipped = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.160)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    voiced: list[float] = []
    timestamp = 0.0
    for fixture in (strong, flipped, strong, flipped, strong):
        for packet in analyzer.accept_samples(
            fixture.samples, sample_rate_hz=16_000, timestamp_s=timestamp
        ):
            if packet.frame.voiced and packet.frame.f0_hz is not None:
                voiced.append(packet.frame.f0_hz)
        timestamp += fixture.duration_s

    assert len(voiced) >= 40
    assert all(f0 == pytest.approx(170.0, abs=8.0) for f0 in voiced), voiced


def test_streaming_pitch_prior_expires_across_a_phrase_boundary() -> None:
    """The continuity prior survives short within-phrase gaps but is dropped
    once silence outlasts PITCH_PRIOR_MAX_SILENCE_S: an onset frame after a
    long pause estimates in isolation (here, the flip frame doubles again),
    proving a stale period cannot pull a whole new phrase."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    gap = silence(sample_rate_hz=16_000, duration_s=0.500)
    flipped = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.200)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    analyzer.accept_samples(gap.samples, sample_rate_hz=16_000, timestamp_s=0.200)
    packets = analyzer.accept_samples(flipped.samples, sample_rate_hz=16_000, timestamp_s=0.700)

    voiced = [p.frame.f0_hz for p in packets if p.frame.voiced and p.frame.f0_hz is not None]
    assert voiced, "expected voiced frames after the pause"
    # Without the (expired) prior the flipped spectrum reads an octave high —
    # the isolated-estimate behavior test_pitch.py pins directly.
    assert voiced[0] == pytest.approx(340.0, abs=8.0)


def test_spectral_conflict_releases_when_the_voice_moves_somewhere_unrelated() -> None:
    """Staying in conflict requires the octave relationship that entering it
    did. Once the voice moves to a pitch unrelated to the disputed candidate
    (450 vs 170: ratio 2.65), continuing to mark frames ambiguous would freeze
    scoring and the rolling median for as long as the note holds."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.280)
    unrelated = sine_wave(frequency_hz=450.0, sample_rate_hz=16_000, duration_s=0.200)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    conflict = analyzer.accept_samples(
        dominant_h2.samples, sample_rate_hz=16_000, timestamp_s=0.200
    )
    assert any("pitch_ambiguous" in p.frame.reasons for p in conflict)

    moved = analyzer.accept_samples(unrelated.samples, sample_rate_hz=16_000, timestamp_s=0.480)
    settled = [p.frame for p in moved if p.frame.timestamp_s >= 0.580]
    assert settled
    assert all(
        frame.voiced
        and frame.f0_hz == pytest.approx(450.0, abs=8.0)
        and "pitch_ambiguous" not in frame.reasons
        for frame in settled
    ), [(frame.timestamp_s, frame.f0_hz, frame.reasons) for frame in moved]


def test_spectral_conflict_cannot_outlive_its_time_budget() -> None:
    """A persistent octave-shaped dispute (sustained dominant H2) stops
    marking frames ambiguous after PITCH_SPECTRAL_CONFLICT_MAX_S: bounded
    uncertainty, not an unbounded scoring outage."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=1.500)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(dominant_h2.samples, sample_rate_hz=16_000, timestamp_s=0.200)

    ambiguous = [p.frame.timestamp_s for p in packets if "pitch_ambiguous" in p.frame.reasons]
    assert ambiguous, "expected the sustained conflict to mark frames first"
    # Conflict entry follows the 100 ms display hold; the budget bounds the
    # ambiguous stretch, and everything after it scores the free reading.
    released = [p.frame for p in packets if p.frame.timestamp_s >= 1.450]
    assert released
    assert all(
        frame.voiced
        and frame.f0_hz == pytest.approx(340.0, abs=8.0)
        and "pitch_ambiguous" not in frame.reasons
        for frame in released
    ), [(frame.timestamp_s, frame.f0_hz, frame.reasons) for frame in packets]


def test_unvoiced_frames_are_never_marked_pitch_ambiguous() -> None:
    """Silence during an unresolved conflict reports insufficient_signal, not
    pitch_ambiguous: ambiguity is a statement about a voiced frame's F0."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.280)
    pause = silence(sample_rate_hz=16_000, duration_s=0.400)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch"),
            exercise=_exercise(),
        )
    )

    frames = []
    scores = []
    timestamp = 0.0
    for fixture in (strong, dominant_h2, pause):
        for packet in analyzer.accept_samples(
            fixture.samples, sample_rate_hz=16_000, timestamp_s=timestamp
        ):
            frames.append(packet.frame)
            if packet.exercise is not None:
                scores.append(packet.exercise)
        timestamp += fixture.duration_s

    assert any("pitch_ambiguous" in frame.reasons for frame in frames)
    assert any(not frame.voiced for frame in frames)
    for frame in frames:
        if not frame.voiced:
            assert "pitch_ambiguous" not in frame.reasons, frame
    # The exercise wire contract mirrors it: silence scores as "unvoiced".
    for score in scores:
        if "unvoiced" in score.reasons:
            assert "pitch_ambiguous" not in score.reasons, score


def test_streaming_analyzer_scores_configured_exercise_frames() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.100)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=fixture.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
            exercise=_exercise(),
        )
    )

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=fixture.sample_rate_hz,
        timestamp_s=0.0,
    )

    scores = [packet.exercise for packet in packets if packet.exercise is not None]
    assert len(scores) == len(packets)
    assert scores[-1].exercise_id == "constant-pitch"
    assert scores[-1].observed_value == pytest.approx(180.0, abs=2.0)
    assert scores[-1].within_target is True
    assert "target_met" in scores[-1].reasons
