"""Pitch context during breathy speech and harmonic changes."""

from __future__ import annotations

import numpy as np
import pytest

from tests.helpers.streaming_audio import (
    deterministic_noise,
    harmonic_complex,
    silence,
    sine_wave,
)
from vocal_analyzer.realtime.core_analyzer import CoreStreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig


def _breathy_mix(frequency_hz: float, duration_s: float) -> np.ndarray:
    """A weak tone buried in noise: voiced in isolation, but only at moderate
    (~0.5) confidence — the breath/sibilant/aspiration zone the two-tier
    voicing acceptance triages (PITCH_STANDALONE_CONFIDENCE)."""
    tone = sine_wave(
        frequency_hz=frequency_hz, sample_rate_hz=16_000, duration_s=duration_s, amplitude=0.12
    )
    noise = deterministic_noise(
        sample_rate_hz=16_000, duration_s=duration_s, amplitude=0.10, seed=99
    )
    return tone.samples + noise.samples


def _voiced_series(chunks: list[np.ndarray]) -> list[tuple[float, float | None]]:
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )
    out: list[tuple[float, float | None]] = []
    timestamp = 0.0
    for chunk in chunks:
        for packet in analyzer.accept_samples(chunk, sample_rate_hz=16_000, timestamp_s=timestamp):
            out.append(
                (packet.frame.timestamp_s, packet.frame.f0_hz if packet.frame.voiced else None)
            )
        timestamp += len(chunk) / 16_000
    return out


def test_streaming_pitch_never_spikes_on_a_breathy_off_context_tail() -> None:
    """The spike class from the real-take forensics: a breath/sibilant stretch
    after real voice reads voiced at moderate confidence with a wild F0
    (praat: unvoiced). The two-tier acceptance must keep every reading it
    does emit near the voice's context (the prior may briefly ride the noise
    near the old pitch — bounded and in-range) and NEVER let the off-context
    ~430 Hz junk through; once the noise stops corroborating, the tail ends
    as an honest gap. Pre-rule, the junk read ~430 Hz voiced — the 300-600 Hz
    towers on the live trace."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    frames = _voiced_series([strong.samples, _breathy_mix(430.0, 0.400)])

    voiced = [f0 for _, f0 in frames if f0 is not None]
    assert voiced, "expected the real voice to read voiced"
    # The junk's own ~430 Hz pitch must never appear: every accepted reading
    # in the breath stretch stays inside the context margin of the real voice
    # (170 x 1.4 = 238) — the noise may briefly wander NEAR the old pitch,
    # but it cannot ratchet away from it, and nothing ever spikes the gauge.
    assert all(f0 <= 240.0 for f0 in voiced), voiced


def test_streaming_pitch_moderate_frames_cannot_ratchet_the_context() -> None:
    """The chain hole from the second real-take forensics: with the last
    ACCEPTED frame as context, a run of moderate junk corroborated itself —
    each breath frame within the margin of the previous junk frame, climbing
    250→350→500 over half a second. The context is now the median of recent
    STANDALONE-confidence pitches and moderate acceptances never steer it, so
    a moderate-only ladder (220→300→420, each step within 1.4x of the last)
    gets exactly one rung: the step near the real voice may read, everything
    beyond the trusted anchor's margin is refused."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    rungs = [(220.0, 11), (300.0, 12), (420.0, 13)]
    ladder = np.concatenate(
        [
            sine_wave(
                frequency_hz=freq, sample_rate_hz=16_000, duration_s=0.080, amplitude=0.12
            ).samples
            + deterministic_noise(
                sample_rate_hz=16_000, duration_s=0.080, amplitude=0.10, seed=seed
            ).samples
            for freq, seed in rungs
        ]
    )
    frames = _voiced_series([strong.samples, ladder])

    voiced = [f0 for _, f0 in frames if f0 is not None]
    assert voiced, "expected the real voice to read voiced"
    # 170 x 1.4 = 238: nothing beyond the trusted anchor's margin may pass,
    # no matter how gradually the junk ratchets its own corroboration.
    assert all(f0 <= 240.0 for f0 in voiced), voiced


def test_streaming_pitch_keeps_breathy_voice_near_its_own_context() -> None:
    """The counterpart the flat-threshold alternative would have destroyed:
    genuinely breathy voice (moderate confidence) that AGREES with the recent
    accepted pitch stays voiced — context corroborates what confidence alone
    cannot."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    frames = _voiced_series([strong.samples, _breathy_mix(178.0, 0.160)])

    breathy = [f0 for t, f0 in frames if t >= 0.220]
    assert breathy, "expected frames in the breathy stretch"
    assert all(f0 is not None and 150.0 <= f0 <= 200.0 for f0 in breathy), breathy


def test_streaming_pitch_off_context_junk_cannot_seed_after_a_pause() -> None:
    """After a phrase boundary there is no context, so a moderate-confidence
    frame must clear the standalone bar alone: breathy 430 Hz junk right
    after silence never reads voiced (and so can never seed the continuity
    prior with a junk period)."""
    gap = silence(sample_rate_hz=16_000, duration_s=0.400)
    frames = _voiced_series([gap.samples, _breathy_mix(430.0, 0.160)])

    assert all(f0 is None for _, f0 in frames), frames


def test_streaming_pitch_holds_its_octave_through_a_harmonic_flip() -> None:
    """Mid-utterance frames where the 2nd harmonic swamps the fundamental used
    to double the live F0 (a sustained spike on the gauge/trace). The analyzer
    feeds each frame the previous voiced estimate, so the continuity prior
    keeps the reading at the true period through a TRANSIENT flip (the
    onset/vowel-transition case the prior exists for — under the
    PITCH_PRIOR_MAX_OVERRIDE_S hold budget)."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    flipped = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.080)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    packets = analyzer.accept_samples(
        strong.samples, sample_rate_hz=16_000, timestamp_s=0.0
    ) + analyzer.accept_samples(
        np.concatenate([flipped.samples, strong.samples]),
        sample_rate_hz=16_000,
        timestamp_s=0.200,
    )

    voiced = [p.frame.f0_hz for p in packets if p.frame.voiced and p.frame.f0_hz is not None]
    assert len(voiced) >= 10
    # Every voiced frame — including all of the harmonic-flipped stretch —
    # stays at the fundamental; none escapes to the octave above.
    assert all(f0 == pytest.approx(170.0, abs=6.0) for f0 in voiced), voiced


def test_streaming_pitch_keeps_a_sustained_dominant_h2_ambiguous() -> None:
    """A dominant second harmonic can persist beyond the continuity budget.

    After the absolute lower-display hold, the free H2 reading may be shown,
    but it remains explicitly ambiguous and unscoreable while lower spectral
    evidence persists.
    """
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(
        frequency_hz=170.0,
        amplitudes=(0.05, 0.8),
        duration_s=0.280,
    )
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        dominant_h2.samples,
        sample_rate_hz=16_000,
        timestamp_s=strong.duration_s,
    )

    settled = [packet for packet in packets if packet.frame.timestamp_s >= 0.400]
    assert settled
    assert all(
        packet.frame.voiced
        and packet.frame.f0_hz == pytest.approx(340.0, abs=8.0)
        and "pitch_ambiguous" in packet.frame.reasons
        for packet in settled
    ), [(packet.frame.f0_hz, packet.frame.reasons) for packet in packets]


def test_ambiguous_h2_release_cannot_poison_later_breathy_voice_context() -> None:
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(
        frequency_hz=170.0,
        amplitudes=(0.05, 0.8),
        duration_s=0.280,
    )
    breathy = _breathy_mix(178.0, 0.200)
    analyzer = CoreStreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    conflict = analyzer.accept_samples(
        dominant_h2.samples,
        sample_rate_hz=16_000,
        timestamp_s=strong.duration_s,
    )
    assert any(
        packet.frame.f0_hz is not None
        and packet.frame.f0_hz >= 300.0
        and "pitch_ambiguous" in packet.frame.reasons
        for packet in conflict
    )

    recovered = analyzer.accept_samples(
        breathy,
        sample_rate_hz=16_000,
        timestamp_s=strong.duration_s + dominant_h2.duration_s,
    )
    settled = [packet.frame for packet in recovered if packet.frame.timestamp_s >= 0.560]
    assert settled
    assert all(
        frame.voiced and frame.f0_hz is not None and 150.0 <= frame.f0_hz <= 200.0
        for frame in settled
    ), [(frame.timestamp_s, frame.f0_hz, frame.reasons) for frame in recovered]
