"""Tests for the realtime StreamingAnalyzer orchestrator."""

from __future__ import annotations

from copy import deepcopy

import numpy as np
import pytest

from tests.helpers.streaming_audio import (
    awkward_chunks,
    deterministic_noise,
    fricative_like_noise,
    harmonic_complex,
    silence,
    sine_wave,
    timestamped_chunks,
    vowel_like_harmonic,
)
from vocal_analyzer.exercises.library import build_exercise_library
from vocal_analyzer.exercises.targets import ExerciseTargetProfile
from vocal_analyzer.realtime.analyzer import StreamingAnalyzer
from vocal_analyzer.realtime.models import RealtimeConfig
from vocal_analyzer.realtime.pitch import PitchEstimate


def _exercise():
    library = build_exercise_library(
        ExerciseTargetProfile(
            pitch_anchor_hz=180.0,
            pitch_low_hz=150.0,
            pitch_high_hz=220.0,
            resonance_anchor_hz=1120.0,
            history_count=2,
        )
    )
    return {exercise.id: exercise for exercise in library}["constant-pitch"]


def _normalized_packets(packets):
    data = [deepcopy(packet.to_dict()) for packet in packets]
    for packet in data:
        packet["status"]["analysis_latency_ms"] = 0.0
    return data


def test_streaming_analyzer_emits_deterministic_packets_for_input_stream() -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.100)
    chunks = timestamped_chunks(
        fixture.samples,
        fixture.sample_rate_hz,
        awkward_chunks(fixture.samples, fixture.sample_rate_hz),
    )
    config = RealtimeConfig(
        sample_rate_hz=fixture.sample_rate_hz,
        enabled_metrics=("levels", "pitch", "rolling_pitch"),
    )

    first = StreamingAnalyzer(config)
    second = StreamingAnalyzer(config)
    first_packets = []
    second_packets = []
    for chunk in chunks:
        first_packets.extend(
            first.accept_samples(
                chunk.samples,
                sample_rate_hz=fixture.sample_rate_hz,
                timestamp_s=chunk.timestamp_s,
            )
        )
        second_packets.extend(
            second.accept_samples(
                chunk.samples,
                sample_rate_hz=fixture.sample_rate_hz,
                timestamp_s=chunk.timestamp_s,
            )
        )

    assert _normalized_packets(first_packets) == _normalized_packets(second_packets)
    assert [packet.packet_index for packet in first_packets] == list(range(5))
    assert first_packets[-1].frame.voiced is True
    assert first_packets[-1].frame.f0_hz == pytest.approx(180.0, abs=2.0)
    assert first_packets[-1].rolling is not None


def test_streaming_analyzer_level_gates_quiet_periodic_room_noise() -> None:
    """A -59 dBFS hum (air filter / fan) must stay unvoiced by default.

    The hum is periodic, so it sails through the autocorrelation confidence
    gate — only the level gates keep the practice ring dark while the room is
    "quiet". Lowering min_level_dbfs (the escape hatch for unusual, very quiet
    setups) must still admit a quiet signal, provided it actually rises above
    an even quieter room bed — a constant tone with no quieter background is
    indistinguishable from the room itself and stays gated.
    """
    hum = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.200,
        amplitude=0.0016,  # RMS ~= -59 dBFS
    )
    room_bed = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=16_000,
        duration_s=0.300,
        amplitude=0.00025,  # RMS ~= -75 dBFS: a room quieter than the hum
    )

    gated = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=hum.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
        )
    )
    permissive = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=hum.sample_rate_hz,
            min_level_dbfs=-80.0,
            enabled_metrics=("levels", "pitch"),
        )
    )

    gated_packets = gated.accept_samples(
        hum.samples, sample_rate_hz=hum.sample_rate_hz, timestamp_s=0.0
    )
    permissive_packets = permissive.accept_samples(
        np.concatenate([room_bed.samples, hum.samples]),
        sample_rate_hz=hum.sample_rate_hz,
        timestamp_s=0.0,
    )

    assert gated_packets and permissive_packets
    assert all(packet.frame.voiced is False for packet in gated_packets)
    assert all(packet.frame.f0_hz is None for packet in gated_packets)
    # Past the bed→hum boundary (80 ms pitch window), the hum reads voiced.
    hum_packets = [p for p in permissive_packets if p.timestamp_s >= 0.400]
    assert hum_packets
    assert all(packet.frame.voiced for packet in hum_packets)


def test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor() -> None:
    """Steady room noise louder than min_level_dbfs must still stay unvoiced.

    Regression for a real session: a filtered room at ~-46 dBFS cleared the
    -50 dBFS absolute gate and logged 50 s of an ~88 Hz "voice" (and formant
    dispersion rows) while the user wasn't speaking. The adaptive gate pins
    the rolling room floor and demands headroom over it, so the noise can
    never read as voice — while speech (here ~-23 dBFS) still does.
    """
    sample_rate_hz = 16_000
    noise = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=1.0,
        amplitude=0.0071,  # RMS ~= -46 dBFS: above the -50 absolute floor
    )
    speech = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.5,
        amplitude=0.1,  # RMS ~= -23 dBFS
    )
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )

    packets = analyzer.accept_samples(
        np.concatenate([noise.samples, speech.samples]),
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    noise_packets = [p for p in packets if p.timestamp_s < 1.0]
    speech_packets = [p for p in packets if p.timestamp_s >= 1.1]
    assert noise_packets and speech_packets
    assert all(packet.frame.voiced is False for packet in noise_packets)
    assert all(packet.frame.f0_hz is None for packet in noise_packets)
    # The live resonance preview shares the gate: no dispersion rows from noise.
    assert all(
        packet.resonance is None or packet.resonance.formant_dispersion_hz is None
        for packet in noise_packets
    )
    assert all(packet.frame.voiced for packet in speech_packets)


def test_streaming_analyzer_warmup_silence_cannot_anchor_the_noise_floor() -> None:
    """Digital silence before capture settles must not disable the gate.

    WebAudio capture commonly opens with a burst of all-zero frames. If those
    anchored the rolling floor, min(noise) * margin would be ~0, the adaptive
    gate would collapse to the absolute floor for the whole window, and the
    -46 dBFS filtered room would read as an ~88 Hz voice again — the exact
    regression the gate exists to stop. NOISE_FLOOR_MIN_RMS keeps warm-up
    zeros out of the floor history.
    """
    sample_rate_hz = 16_000
    warmup = np.zeros(int(sample_rate_hz * 0.5), dtype=np.float32)
    noise = sine_wave(
        frequency_hz=95.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=1.0,
        amplitude=0.0071,  # RMS ~= -46 dBFS: above the -50 absolute floor
    )
    speech = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.5,
        amplitude=0.1,  # RMS ~= -23 dBFS
    )
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "resonance"),
        )
    )

    packets = analyzer.accept_samples(
        np.concatenate([warmup, noise.samples, speech.samples]),
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    noise_packets = [p for p in packets if 0.5 <= p.timestamp_s < 1.5]
    speech_packets = [p for p in packets if p.timestamp_s >= 1.6]
    assert noise_packets and speech_packets
    assert all(packet.frame.voiced is False for packet in noise_packets)
    assert all(packet.frame.f0_hz is None for packet in noise_packets)
    assert all(packet.frame.voiced for packet in speech_packets)


def test_streaming_analyzer_loud_continuous_input_never_gates_itself() -> None:
    """With no quiet frame in the window, the adaptive gate stays capped below
    speech level — sustained loud phonation must not read as its own room."""
    tone = sine_wave(
        frequency_hz=180.0,
        sample_rate_hz=16_000,
        duration_s=1.0,
        amplitude=0.1,
    )
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=tone.sample_rate_hz,
            enabled_metrics=("levels", "pitch"),
        )
    )

    packets = analyzer.accept_samples(
        tone.samples, sample_rate_hz=tone.sample_rate_hz, timestamp_s=0.0
    )

    assert packets
    # The very first frame's analysis window is mostly buffer fill (20 ms of
    # tone in an 80 ms window): its confidence sits under the standalone
    # voicing bar with no accepted context yet, so it demotes to an honest
    # gap (PITCH_STANDALONE_CONFIDENCE). The gate under test concerns the
    # steady state — every frame after the first must stay voiced.
    assert all(packet.frame.voiced for packet in packets[1:])


@pytest.mark.parametrize("sample_rate_hz", [16_000, 48_000])
def test_streaming_analyzer_handles_common_sample_rates(sample_rate_hz: int) -> None:
    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=sample_rate_hz, duration_s=0.100)
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=sample_rate_hz,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        )
    )

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=sample_rate_hz,
        timestamp_s=0.0,
    )

    assert len(packets) == 5
    assert packets[-1].timestamp_s == pytest.approx(0.080)
    assert packets[-1].frame.f0_hz == pytest.approx(180.0, abs=2.0)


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
    analyzer = StreamingAnalyzer(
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


def test_streaming_pitch_trusted_anchors_expire_even_without_a_prior() -> None:
    """A prior release can null _pitch_prior_f0 while trusted anchors live
    (the released frame's free re-estimate demotes or reads unvoiced). The
    silence expiry used to be gated on the prior being non-null, so from that
    state the counter froze and the anchors survived ANY silence — a
    moderate-confidence phrase minutes later was accepted against stale
    context. The state is seeded directly: reaching it through audio needs a
    flip transient collapsing into silence at exactly the release frame,
    which synthetic fixtures hit only by accident."""
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )
    for f0 in (170.0, 170.0, 170.0):
        analyzer._pitch_trusted_f0s.append(f0)
    analyzer._pitch_prior_f0 = None  # the release-then-demotion terminal state

    gap = silence(sample_rate_hz=16_000, duration_s=0.400)
    analyzer.accept_samples(gap.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    assert not analyzer._pitch_trusted_f0s, "anchors must expire with the silence"

    frames = [
        p.frame
        for p in analyzer.accept_samples(
            _breathy_mix(175.0, 0.160), sample_rate_hz=16_000, timestamp_s=0.400
        )
    ]
    assert all(not f.voiced for f in frames), (
        "a moderate post-silence phrase must not be accepted against anchors "
        "the silence should have retired"
    )


def test_streaming_pitch_partial_context_is_not_a_quorum() -> None:
    """The median of a split partial deque lands BETWEEN registers — (170,
    500) reads 335 — and accepted moderate junk that agreed with neither
    anchor. Until all three anchors have spoken, moderate frames must stand
    on confidence alone. Seeded directly: a split pair arises in the first
    two standalone frames of a context lifetime (e.g. one real anchor plus
    one borderline-standalone breath seed, both observed in real takes)."""
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )
    analyzer._pitch_trusted_f0s.append(170.0)
    analyzer._pitch_trusted_f0s.append(500.0)
    analyzer._pitch_prior_f0 = None

    frames = [
        p.frame
        for p in analyzer.accept_samples(
            _breathy_mix(430.0, 0.200), sample_rate_hz=16_000, timestamp_s=0.0
        )
    ]
    assert all(not f.voiced for f in frames), (
        "moderate junk between two split anchors must not ride their median"
    )


def test_ambiguous_moderate_pitch_stays_acoustically_voiced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Uncertain F0 is unscored, but `% voiced` still describes acoustics."""
    import vocal_analyzer.realtime.analyzer as analyzer_module

    monkeypatch.setattr(
        analyzer_module,
        "estimate_f0",
        lambda *_args, **_kwargs: PitchEstimate(
            f0_hz=340.0,
            confidence=0.6,
            voiced=True,
            window_duration_s=0.080,
            prior_override=True,
        ),
    )
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        )
    )

    packet = analyzer.accept_samples(
        np.full(320, 0.1, dtype=np.float32),
        sample_rate_hz=16_000,
        timestamp_s=0.0,
    )[0]

    assert packet.frame.voiced is True
    assert packet.frame.f0_hz is None
    assert "pitch_ambiguous" in packet.frame.reasons
    assert packet.rolling is not None
    assert packet.rolling.percentage_voiced == 1.0


def test_streaming_pitch_holds_its_octave_through_a_harmonic_flip() -> None:
    """Mid-utterance frames where the 2nd harmonic swamps the fundamental used
    to double the live F0 (a sustained spike on the gauge/trace). The analyzer
    feeds each frame the previous voiced estimate, so the continuity prior
    keeps the reading at the true period through a TRANSIENT flip (the
    onset/vowel-transition case the prior exists for — under the
    PITCH_PRIOR_MAX_OVERRIDE_S hold budget)."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    flipped = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.080)
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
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


@pytest.mark.parametrize(("decay_s", "latest_upper_s"), [(0.2, 0.46), (0.4, 0.56)])
def test_reverberant_lower_tail_cannot_extend_the_old_octave_display_hold(
    decay_s: float,
    latest_upper_s: float,
) -> None:
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    duration_s = 0.800
    times = np.arange(round(16_000 * duration_s)) / 16_000
    upper = 0.5 * np.sin(2.0 * np.pi * 340.0 * times)
    lower_tail = 0.1 * np.exp(-times / decay_s) * np.sin(2.0 * np.pi * 170.0 * times)
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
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


@pytest.mark.parametrize("seed", [0, 17, 113, 616, 999])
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
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=("levels", "pitch"))
    )

    packets = analyzer.accept_samples(samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0)

    assert not any("pitch_ambiguous" in packet.frame.reasons for packet in packets)
    final_f0 = packets[-1].frame.f0_hz
    assert final_f0 == pytest.approx(281.0, abs=8.0)


def test_streaming_pitch_characterizes_ambiguous_octave_jump_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pin the frames the continuity prior knowingly decides by context.

    A 170→340 Hz jump is the irreducible autocorrelation ambiguity behind
    issue #460: the new note has a real peak at the old 170 Hz period, so the
    prior holds that peak until its time budget expires.  Keep this behavioral
    characterization separate from how downstream consumers label or score
    those frames.
    """
    import vocal_analyzer.realtime.analyzer as analyzer_module

    original_estimate_f0 = analyzer_module.estimate_f0
    estimates: list[PitchEstimate] = []

    def record_estimate(*args, **kwargs) -> PitchEstimate:
        estimate = original_estimate_f0(*args, **kwargs)
        estimates.append(estimate)
        return estimate

    monkeypatch.setattr(analyzer_module, "estimate_f0", record_estimate)
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    after = sine_wave(frequency_hz=340.0, sample_rate_hz=16_000, duration_s=0.400)
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(before.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    estimates.clear()
    packets = analyzer.accept_samples(
        after.samples,
        sample_rate_hz=16_000,
        timestamp_s=before.duration_s,
    )

    overrides = [estimate for estimate in estimates if estimate.prior_override]
    assert len(overrides) == 6
    assert all(estimate.f0_hz == pytest.approx(170.0, abs=6.0) for estimate in overrides)

    # Two earlier packets still contain the old note in the trailing 80 ms
    # analysis window.  The next six are the actual prior decisions above;
    # the free re-estimate then releases directly to 340 Hz.
    held = [packet.frame.f0_hz for packet in packets[2:8]]
    assert all(f0 == pytest.approx(170.0, abs=6.0) for f0 in held)
    assert packets[8].frame.f0_hz == pytest.approx(340.0, abs=8.0)


def test_streaming_pitch_marks_octave_jump_overrides_unscored() -> None:
    """A deliberate octave jump may be held for display continuity, but the
    old-octave guesses must be explicit and absent from exercise scoring."""
    before = sine_wave(frequency_hz=170.0, sample_rate_hz=16_000, duration_s=0.200)
    after = sine_wave(frequency_hz=340.0, sample_rate_hz=16_000, duration_s=0.400)
    analyzer = StreamingAnalyzer(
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
    assert all(
        packet.frame.f0_hz == pytest.approx(170.0, abs=6.0)
        for packet in voiced_ambiguous
    )
    assert all(packet.exercise is not None for packet in ambiguous)
    assert all(packet.exercise.observed_value is None for packet in ambiguous if packet.exercise)
    assert all(
        "pitch_ambiguous" in packet.exercise.reasons
        for packet in ambiguous
        if packet.exercise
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
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    analyzer.accept_samples(gap.samples, sample_rate_hz=16_000, timestamp_s=0.200)
    packets = analyzer.accept_samples(flipped.samples, sample_rate_hz=16_000, timestamp_s=0.700)

    voiced = [p.frame.f0_hz for p in packets if p.frame.voiced and p.frame.f0_hz is not None]
    assert voiced, "expected voiced frames after the pause"
    # Without the (expired) prior the flipped spectrum reads an octave high —
    # the isolated-estimate behaviour test_pitch.py pins directly.
    assert voiced[0] == pytest.approx(340.0, abs=8.0)


def test_spectral_conflict_releases_when_the_voice_moves_somewhere_unrelated() -> None:
    """Staying in conflict requires the octave relationship that entering it
    did. Once the voice moves to a pitch unrelated to the disputed candidate
    (450 vs 170: ratio 2.65), continuing to mark frames ambiguous would freeze
    scoring and the rolling median for as long as the note holds."""
    strong = harmonic_complex(frequency_hz=170.0, amplitudes=(0.8, 0.15), duration_s=0.200)
    dominant_h2 = harmonic_complex(frequency_hz=170.0, amplitudes=(0.05, 0.8), duration_s=0.280)
    unrelated = sine_wave(frequency_hz=450.0, sample_rate_hz=16_000, duration_s=0.200)
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
        RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels", "pitch"))
    )

    analyzer.accept_samples(strong.samples, sample_rate_hz=16_000, timestamp_s=0.0)
    packets = analyzer.accept_samples(
        dominant_h2.samples, sample_rate_hz=16_000, timestamp_s=0.200
    )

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
    analyzer = StreamingAnalyzer(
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
    analyzer = StreamingAnalyzer(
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


def test_streaming_analyzer_windows_multi_hop_chunks_by_frame_position(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import vocal_analyzer.realtime.analyzer as analyzer_module

    observed_tail_values: list[float] = []

    def estimate_from_window_tail(samples, *, sample_rate_hz: int, **_kwargs):
        assert sample_rate_hz == 16_000
        assert len(samples) > 0
        observed_tail_values.append(float(samples[-1]))
        return PitchEstimate(
            f0_hz=round(float(samples[-1]) * 1000.0, 1),
            confidence=1.0,
            voiced=True,
            window_duration_s=len(samples) / sample_rate_hz,
        )

    monkeypatch.setattr(analyzer_module, "estimate_f0", estimate_from_window_tail)
    analyzer = StreamingAnalyzer(
        RealtimeConfig(
            sample_rate_hz=16_000,
            packet_duration_s=0.020,
            enabled_metrics=("levels", "pitch", "rolling_pitch"),
        )
    )
    samples = np.concatenate(
        (
            np.full(320, 0.1, dtype=np.float32),
            np.full(320, 0.2, dtype=np.float32),
            np.full(320, 0.3, dtype=np.float32),
        )
    )

    packets = analyzer.accept_samples(samples, sample_rate_hz=16_000, timestamp_s=0.0)

    assert [packet.frame.f0_hz for packet in packets] == [100.0, 200.0, 300.0]
    assert [packet.input.peak for packet in packets] == pytest.approx([0.1, 0.2, 0.3])
    assert packets[-1].rolling is not None
    assert packets[-1].rolling.median_f0_hz == pytest.approx(200.0)
    assert observed_tail_values == pytest.approx([0.1, 0.2, 0.3])


def test_disabled_metrics_skip_heavy_preview_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    import vocal_analyzer.realtime.analyzer as analyzer_module

    def fail(*_args, **_kwargs):
        raise AssertionError("disabled preview module should not run")

    monkeypatch.setattr(analyzer_module, "estimate_f0", fail)
    monkeypatch.setattr(
        analyzer_module.StreamingSibilantAccumulator,
        "add_samples",
        fail,
    )
    monkeypatch.setattr(analyzer_module, "estimate_live_quality", fail)
    # Resonance now runs through a decimator + accumulator constructed only when
    # the metric is enabled; a levels-only analyzer must construct neither.
    monkeypatch.setattr(analyzer_module, "StreamingDecimator", fail)
    monkeypatch.setattr(analyzer_module, "StreamingResonanceAccumulator", fail)

    fixture = sine_wave(frequency_hz=180.0, sample_rate_hz=16_000, duration_s=0.040)
    analyzer = StreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000, enabled_metrics=("levels",)))

    packets = analyzer.accept_samples(
        fixture.samples,
        sample_rate_hz=16_000,
        timestamp_s=0.0,
    )

    assert packets
    assert packets[0].frame.confidence == "unavailable"
    assert packets[0].frame.reasons == ("final_only",)
    assert packets[0].rolling is None
    assert packets[0].sibilants is None
    assert packets[0].quality is None
    assert packets[0].resonance is None


def test_sibilant_segments_survive_a_vowel_to_fricative_transition() -> None:
    """The 80 ms pitch window still reads voiced through a fricative onset;
    the frame-local periodicity veto must not let that delete /s/ segments.
    A short post-vowel fricative therefore yields the same sibilant output
    whether or not the pitch lane is enabled."""
    sample_rate_hz = 44_100
    vowel = vowel_like_harmonic(
        f0_hz=180.0,
        sample_rate_hz=sample_rate_hz,
        duration_s=0.3,
    ).samples
    fricative = fricative_like_noise(
        sample_rate_hz=sample_rate_hz,
        duration_s=0.06,
        amplitude=0.4,
    ).samples
    samples = np.concatenate([vowel, fricative])

    results = {}
    for label, metrics in (
        ("with_pitch", ("levels", "pitch", "sibilants")),
        ("without_pitch", ("levels", "sibilants")),
    ):
        analyzer = StreamingAnalyzer(
            RealtimeConfig(sample_rate_hz=sample_rate_hz, enabled_metrics=metrics)
        )
        packets = analyzer.accept_samples(
            samples, sample_rate_hz=sample_rate_hz, timestamp_s=0.0
        )
        last = next(p.sibilants for p in reversed(packets) if p.sibilants is not None)
        results[label] = last

    assert results["with_pitch"].segment_count == results["without_pitch"].segment_count
    assert results["with_pitch"].segment_count >= 1
    assert results["with_pitch"].total_duration_s == pytest.approx(
        results["without_pitch"].total_duration_s
    )


def test_streaming_analyzer_rejects_sample_rate_mismatch_and_bad_samples() -> None:
    analyzer = StreamingAnalyzer(RealtimeConfig(sample_rate_hz=16_000))

    with pytest.raises(ValueError, match="sample_rate_hz"):
        analyzer.accept_samples(np.zeros(320), sample_rate_hz=48_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="mono"):
        analyzer.accept_samples(np.zeros((2, 320)), sample_rate_hz=16_000, timestamp_s=0.0)
    with pytest.raises(ValueError, match="finite"):
        analyzer.accept_samples(np.array([0.0, np.nan]), sample_rate_hz=16_000, timestamp_s=0.0)
