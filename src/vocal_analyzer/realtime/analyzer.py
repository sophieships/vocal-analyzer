"""Realtime engine orchestrator with no web or browser dependencies."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import replace

import numpy as np

from vocal_analyzer.exercises.models import ExerciseFrameScore
from vocal_analyzer.exercises.scoring import score_exercise_frame
from vocal_analyzer.realtime.levels import LevelMetrics, compute_level_metrics
from vocal_analyzer.realtime.models import (
    RealtimeConfidenceLabel,
    RealtimeConfig,
    RealtimeFrameMetrics,
    RealtimeInputMetrics,
    RealtimePacket,
    RealtimeQualityEstimate,
    RealtimeReasonCode,
    RealtimeResonanceEstimate,
    RealtimeRollingMetrics,
    RealtimeSibilantEstimate,
    RealtimeStatus,
)
from vocal_analyzer.realtime.pitch import (
    FRAME_PERIODICITY_VOICED_THRESHOLD,
    PitchEstimate,
    estimate_f0,
    frame_periodicity_at,
    has_lower_octave_spectral_support,
)
from vocal_analyzer.realtime.quality import estimate_live_quality
from vocal_analyzer.realtime.resampling import StreamingDecimator
from vocal_analyzer.realtime.resonance import StreamingResonanceAccumulator
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer
from vocal_analyzer.realtime.rolling_stats import RollingPitchStats
from vocal_analyzer.realtime.sibilants import StreamingSibilantAccumulator

# Per-metric analysis windows. Each trades update cadence against estimator
# variance: the scheduler fires every packet, but each estimator reads a
# trailing window sized to how much signal that estimator needs to be stable,
# not to how often we can afford to update. Longer window = steadier reading,
# more lag before it reflects a change. These are empirically tuned operating
# points, not cited constants; the values below are exercised behaviorally by
# tests/test_realtime/test_analyzer.py (e.g.
# test_streaming_analyzer_handles_common_sample_rates asserts an 80 ms pitch
# window recovers a 180 Hz tone) rather than pinned by name.
#
#   PITCH_WINDOW_S    autocorrelation F0 needs a few periods of the lowest
#                     supported pitch to lock; 80 ms spans ~7 cycles at
#                     ~90 Hz, enough to be stable without smearing fast glides.
#   QUALITY_WINDOW_S  SNR/level stats want more frames to average noise out,
#                     so 120 ms sits above the pitch window.
#   RESONANCE_WINDOW_S  LPC formant medians are the noisiest estimate here and
#                     need the longest horizon; 300 ms sizes the ring buffer
#                     here, while the accumulator medians over resonance.py's
#                     own RESONANCE_WINDOW_S default (it is constructed below
#                     without window_duration_s) — the two 300 ms constants
#                     are independent and must be retuned together.
#   SIBILANT_FRAME_S  a single 25 ms spectral frame, matching the batch
#                     detector's FRAME_DURATION_S so live and offline frication
#                     decisions use the same grid.
PITCH_WINDOW_S = 0.080
QUALITY_WINDOW_S = 0.120
RESONANCE_WINDOW_S = 0.300
SIBILANT_FRAME_S = 0.025

# How long silence may run before the F0 continuity prior (pitch.py's
# octave-flip guard) is dropped. Within-phrase pauses (plosive closures,
# breaths mid-sentence) sit well under this, so the prior survives them; a
# gap past ~300 ms reads as a phrase boundary, after which the next onset
# should lock free rather than be pulled toward the previous phrase's period.
PITCH_PRIOR_MAX_SILENCE_S = 0.300

# How long the prior may keep OVERRIDING the frame's own strongest period
# before it is released. On any single frame the two cases are
# indistinguishable — an octave-flip transient (the prior is right, hold) and
# a genuine octave-up jump (the prior is wrong: the old period is twice the
# new one, where every periodic signal has a real peak, so the near-tie keeps
# passing) — so time decides. Flip transients at voicing onsets and vowel
# transitions last a frame or two; a disagreement that persists past ~100 ms
# (the shortest stretch that reads as a pitch event rather than a blip) means
# the voice really moved. The contextual value stays on the gauge for ≤100 ms,
# but every emitted override is marked ``pitch_ambiguous`` and excluded from
# pitch scores; holding indefinitely wedged the whole surface at the old octave
# until a phrase boundary. On release the frame is re-estimated free, so at a
# 20 ms cadence at most 5 marked OLD-OCTAVE readings precede the free reading.
# If lower spectral evidence still disputes that release, the free reading is
# itself marked ambiguous until the conflict clears; spectral evidence can
# extend uncertainty, but never the old-octave display hold.
#
# This budget also covers source-time discontinuities (backpressure sheds
# whole queued chunks upstream, splicing the audio while the sample-derived
# timestamps jump), so no separate gap detection is needed: the ring buffer
# splices pre-gap audio into every post-gap analysis window for one window
# length regardless, and those spliced windows either legitimately re-derive
# the old period (re-seeding the prior with the same value a gap reset would
# have cleared) or dilute it until the prior stands down on its own — probed
# empirically: frame-for-frame identical output with and without an explicit
# timestamp-gap reset, in both the voiced-splice and quiet-tail cases.
PITCH_PRIOR_MAX_OVERRIDE_S = 0.100
PITCH_OCTAVE_RATIO_MIN = 1.8
PITCH_OCTAVE_RATIO_MAX = 2.2

# Bound on how long a spectral conflict may keep marking frames ambiguous.
# Ambiguous frames are unscored and excluded from rolling pitch, so an
# unbounded conflict is a scoring outage that freezes the practice gauge's
# median at a stale value — worse than briefly scoring a genuinely disputed
# note. One second comfortably covers real dominant-H2 stretches (which
# resolve in well under a second) while keeping the worst case shorter than a
# sustained-note exercise. The odd-harmonic gate that ENTERS this state
# cannot be made stricter instead: any fundamental strong enough to clear a
# higher threshold also prevents the octave flip that creates the conflict,
# so a low entry gate plus this bound is the shape of the protection.
PITCH_SPECTRAL_CONFLICT_MAX_S = 1.0

# Voicing acceptance for the preview F0. The batch engine runs a ~0.45 praat
# voicing threshold plus octave-cost Viterbi over the whole recording; the
# realtime path has neither, and its permissive 0.30 confidence floor let
# structured noise — breath tails, sibilants, plosive aspiration — read as
# voiced at 300-600 Hz for a few frames: the pitch-spike class verified
# against a real practice take, where praat called 18 of the 20 live spike
# clusters entirely unvoiced. Measured on that take, praat-agreed voiced
# frames sit at confidence 0.76-0.98 (p10-p90) while the junk sits at
# 0.32-0.61 — nearly separable, but a flat threshold in the gap still costs
# breathy real speech. Acceptance is therefore two-tier: a confidence at or
# above the standalone bar is trusted on its own; below it, the frame must
# agree with the recent accepted pitch (within the context margin of the
# continuity prior, which already carries exactly the right memory —
# PITCH_PRIOR_MAX_SILENCE_S). Junk is both moderate AND off-context; breathy
# real speech is moderate but on-context; an onset after a phrase boundary
# has no context and must clear the bar alone (real vowel onsets do).
# Replayed on the reference take: 38 spike clusters -> 3 (the survivors are
# fry-vs-modal register disagreements, not spikes) at ~97% praat-voiced
# recall; the ~1.5 s of borderline breathy frames this demotes render as
# honest gaps instead of unreliable numbers.
PITCH_STANDALONE_CONFIDENCE = 0.75
PITCH_CONTEXT_MARGIN = 1.4  # ratio to the trusted context a moderate frame must stay within
# The context a moderate frame is checked against is the MEDIAN of the last
# few STANDALONE-confidence pitches — and moderate acceptances never steer
# it. Anchoring both ways matters: with the last accepted frame as context,
# a run of moderate junk chained its own corroboration (each breath frame
# within the margin of the previous junk frame, ratcheting 250→350→500 over
# half a second on a real take), and one standalone-confidence junk frame at
# a breath transient could anchor a whole chain. A median over three trusted
# frames makes a lone junk anchor harmless (the other two out-vote it) while
# following any genuine move that holds standalone confidence for two frames.
PITCH_CONTEXT_ANCHORS = 3

# Adaptive voicing gate (commit 82be8b9, "adaptive noise floor — voicing needs
# headroom over the room"). The absolute floor (RealtimeConfig.min_level_dbfs)
# cannot know any one room: a filtered room at -46 dBFS sails over a -50 gate
# and its rumble reads as an ~88 Hz "voice" for a whole session. So track the
# quietest recent packet RMS and require voicing to clear it by a margin —
# speech rides well above its own room (soft speech ~12-15 dB, conversation
# 20+), while steady noise by definition cannot out-climb itself. The four
# constants below are empirically tuned from that adaptive-gate work; the
# regression tests named per constant live in
# tests/test_realtime/test_analyzer.py.
#
# 10 s of rolling packet RMS: long enough to hold a genuine quiet frame
# between phrases, short enough to follow a changing room. The gate behavior
# is exercised by
# test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor, but
# that test feeds only ~1.5 s of audio — the 10 s window length itself is
# not pinned by any test.
NOISE_FLOOR_WINDOW_S = 10.0
# 10 dB of required headroom over the tracked room floor: below the soft-speech
# margin (~12-15 dB) so real speech still passes, above steady noise's own
# self-margin (~0 dB) so it stays gated. Pinned by
# test_streaming_analyzer_noise_floor_gates_room_above_absolute_floor.
NOISE_FLOOR_MARGIN_DB = 10.0
# The adaptive gate never rises above this, so continuous loud input (no
# quiet frame left in the window) cannot gate itself. Pinned by
# test_streaming_analyzer_loud_continuous_input_never_gates_itself.
ADAPTIVE_GATE_CEILING_DBFS = -30.0
# Frames below this RMS are digital silence (mic warm-up zeros), not room
# tone; letting them anchor the floor would disable the gate for a window.
# Pinned by test_streaming_analyzer_warmup_silence_cannot_anchor_the_noise_floor.
NOISE_FLOOR_MIN_RMS = 1e-5


class StreamingAnalyzer:
    """Coordinate realtime preview modules over incoming mono PCM samples.

    Threading contract: **not thread-safe; single-owner-thread.** This object
    carries mutable streaming state (the ring buffer, frame scheduler, rolling
    pitch/sibilant accumulators, and noise-floor history) with no internal
    locking, so exactly one thread may call ``accept_samples`` over the life of
    an instance. Concurrent calls would corrupt that state and are a programming
    error, not a supported mode.

    In the web integration this contract is satisfied by the per-session worker
    thread in ``vocal_analyzer.web.realtime_sessions``: each
    ``RealtimeSession`` constructs one ``StreamingAnalyzer`` and only its single
    ``_worker_loop`` thread ever touches it (``self._analyzer.accept_samples``).
    The transport thread communicates with the worker exclusively through the
    bounded queues — it never calls into the analyzer directly. See
    ``RealtimeSession``'s class docstring for the matching lock discipline.
    """

    def __init__(self, config: RealtimeConfig | None = None) -> None:
        self.config = RealtimeConfig() if config is None else config
        # Voicing level gate as linear RMS: steady room noise (fans, HVAC) is
        # periodic enough to pass the autocorrelation confidence gate, so the
        # pitch and resonance estimators also require at least this much
        # signal before a frame may read as voiced.
        self._min_voiced_rms: float = max(1e-4, 10.0 ** (self.config.min_level_dbfs / 20.0))
        # Rolling per-packet RMS history backing the adaptive gate.
        self._noise_rms: deque[float] = deque(
            maxlen=max(1, round(NOISE_FLOOR_WINDOW_S / self.config.packet_duration_s))
        )
        self._buffer = MonoRingBuffer(
            sample_rate_hz=self.config.sample_rate_hz,
            max_duration_s=max(self.config.rolling_window_s, RESONANCE_WINDOW_S, 1.0),
        )
        self._scheduler = FrameScheduler(
            sample_rate_hz=self.config.sample_rate_hz,
            hop_duration_s=self.config.packet_duration_s,
        )
        self._rolling_pitch = RollingPitchStats(
            window_duration_s=self.config.rolling_window_s,
        )
        # Continuity prior for the preview F0 estimator (see pitch.py): the last
        # voiced estimate, cleared once silence outlasts a phrase boundary so a
        # fresh utterance locks free instead of inheriting a stale period.
        self._pitch_prior_f0: float | None = None
        self._pitch_prior_silence_s: float = 0.0
        self._pitch_prior_override_s: float = 0.0
        # Lower candidate that still has spectral support after the absolute
        # old-octave display hold expires. While it persists, free estimates
        # are shown but remain ambiguous/unscoreable.
        self._pitch_spectral_conflict_f0: float | None = None
        self._pitch_spectral_conflict_s = 0.0
        # Trusted context for the two-tier voicing acceptance: the last few
        # standalone-confidence pitches (median = the anchor a moderate frame
        # must corroborate). Shares the prior's silence lifecycle.
        self._pitch_trusted_f0s: deque[float] = deque(maxlen=PITCH_CONTEXT_ANCHORS)
        self._sibilants = StreamingSibilantAccumulator(
            sample_rate_hz=self.config.sample_rate_hz,
            window_duration_s=self.config.rolling_window_s,
        )
        # Resonance analyzes a decimated 16 kHz stream (see StreamingDecimator):
        # LPC order ~18 over the 0-8 kHz formant band, matching the offline
        # engine, instead of order ~50 over the native 0-24 kHz band. Sibilants
        # deliberately stay on the native stream above — their spectral moment
        # band reaches 11 kHz, which 16 kHz's 8 kHz Nyquist would silently clip.
        self._decimator: StreamingDecimator | None = None
        self._resonance: StreamingResonanceAccumulator | None = None
        if "resonance" in self.config.enabled_metrics:
            self._decimator = StreamingDecimator(source_rate_hz=self.config.sample_rate_hz)
            self._resonance = StreamingResonanceAccumulator(
                sample_rate_hz=self._decimator.output_rate_hz,
            )

    def accept_samples(
        self,
        samples: np.ndarray,
        *,
        sample_rate_hz: int,
        timestamp_s: float,
    ) -> list[RealtimePacket]:
        """Accept one source chunk and return packets for crossed frame boundaries."""
        if sample_rate_hz != self.config.sample_rate_hz:
            raise ValueError("sample_rate_hz must match RealtimeConfig.sample_rate_hz")
        mono = np.asarray(samples, dtype=np.float32)
        if mono.ndim != 1:
            raise ValueError("samples must be a mono 1-D array")
        if not np.all(np.isfinite(mono)):
            raise ValueError("samples must be finite")

        self._buffer.append(mono, timestamp_s=timestamp_s)
        positions = self._scheduler.accept(len(mono), timestamp_s=timestamp_s)

        packets: list[RealtimePacket] = []
        for position in positions:
            frame_started = time.perf_counter()
            end_sample = min(
                position.sample_index + self._scheduler.hop_samples,
                self._buffer.total_samples_written,
            )
            frame_samples = self._buffer.window_ending_at(
                end_sample,
                self.config.packet_duration_s,
            )
            levels = compute_level_metrics(frame_samples)
            if levels.rms > NOISE_FLOOR_MIN_RMS:
                self._noise_rms.append(levels.rms)
            input_metrics = _input_metrics_from_levels(
                levels,
                sample_rate_hz=sample_rate_hz,
            )
            pitch = self._estimate_pitch_if_enabled(end_sample)
            frame = self._frame_metrics(position.timestamp_s, levels, pitch)
            rolling = self._rolling_metrics_if_enabled(position.timestamp_s, pitch)
            sibilants = self._sibilants_if_enabled(end_sample, pitch)
            quality = self._quality_if_enabled(end_sample)
            resonance = self._resonance_if_enabled(frame_samples)
            exercise = self._exercise_score(position.timestamp_s, frame, resonance)
            latency_ms = (time.perf_counter() - frame_started) * 1000.0
            packets.append(
                RealtimePacket(
                    packet_index=position.packet_index,
                    timestamp_s=position.timestamp_s,
                    input=input_metrics,
                    frame=frame,
                    rolling=rolling,
                    sibilants=sibilants,
                    quality=quality,
                    resonance=resonance,
                    exercise=exercise,
                    status=RealtimeStatus(
                        analysis_latency_ms=round(latency_ms, 3),
                        queue_depth=0,
                    ),
                )
            )
        return packets

    def _voicing_min_rms(self) -> float:
        """The linear RMS a frame must clear to read as voiced.

        The configured absolute floor, or the rolling room floor plus the
        headroom margin, whichever is higher (capped so loud continuous input
        never gates itself).
        """
        if not self._noise_rms:
            return self._min_voiced_rms
        margin: float = 10.0 ** (NOISE_FLOOR_MARGIN_DB / 20.0)
        ceiling: float = 10.0 ** (ADAPTIVE_GATE_CEILING_DBFS / 20.0)
        adaptive = min(min(self._noise_rms) * margin, ceiling)
        # The ceiling bounds only the adaptive term: a configured absolute
        # floor above -30 dBFS still wins, by explicit user choice.
        return max(self._min_voiced_rms, adaptive)

    def _estimate_pitch_if_enabled(self, end_sample: int) -> PitchEstimate | None:
        if not _metric_enabled(self.config, "pitch", "rolling_pitch"):
            return None
        window = self._buffer.window_ending_at(end_sample, PITCH_WINDOW_S)
        min_rms = self._voicing_min_rms()
        conflict_f0_hz = self._pitch_spectral_conflict_f0
        spectral_conflict_active = conflict_f0_hz is not None
        if conflict_f0_hz is not None:
            released = estimate_f0(
                window,
                sample_rate_hz=self.config.sample_rate_hz,
                pitch_floor_hz=self.config.pitch_floor_hz,
                pitch_ceiling_hz=self.config.pitch_ceiling_hz,
                min_rms=min_rms,
            )
            released_ratio = (
                released.f0_hz / conflict_f0_hz
                if released.voiced and released.f0_hz is not None
                else None
            )
            free_agrees_with_lower = (
                released_ratio is not None
                and 1.0 / PITCH_CONTEXT_MARGIN <= released_ratio <= PITCH_CONTEXT_MARGIN
            )
            # Staying in conflict requires the same octave relationship that
            # entering it did: once the voice moves somewhere unrelated (or
            # goes unvoiced), the H1-vs-H2 ambiguity this state models no
            # longer describes the signal, and marking those frames would
            # freeze scoring and the rolling median indefinitely. The time
            # budget bounds even a persistent octave-shaped conflict — the
            # protection against sustained dominant H2 is uncertainty for a
            # bounded moment, not an unbounded scoring outage.
            still_octave_related = (
                released_ratio is not None
                and PITCH_OCTAVE_RATIO_MIN <= released_ratio <= PITCH_OCTAVE_RATIO_MAX
            )
            self._pitch_spectral_conflict_s += self.config.packet_duration_s
            if (
                free_agrees_with_lower
                or not still_octave_related
                or self._pitch_spectral_conflict_s > PITCH_SPECTRAL_CONFLICT_MAX_S
                or not has_lower_octave_spectral_support(
                    window,
                    sample_rate_hz=self.config.sample_rate_hz,
                    lower_f0_hz=conflict_f0_hz,
                )
            ):
                self._pitch_spectral_conflict_f0 = None
                spectral_conflict_active = False
                estimate = released
            else:
                # The old display hold has ended. Show the free reading, but
                # retain explicit uncertainty until lower evidence clears.
                estimate = replace(released, prior_override=True)
        else:
            estimate = estimate_f0(
                window,
                sample_rate_hz=self.config.sample_rate_hz,
                pitch_floor_hz=self.config.pitch_floor_hz,
                pitch_ceiling_hz=self.config.pitch_ceiling_hz,
                min_rms=min_rms,
                previous_f0_hz=self._pitch_prior_f0,
            )
        if estimate.prior_override and not spectral_conflict_active:
            self._pitch_prior_override_s += self.config.packet_duration_s
            if self._pitch_prior_override_s > PITCH_PRIOR_MAX_OVERRIDE_S:
                # Re-estimate free when the bounded hold expires.  An apparent
                # octave-up can still be a sustained dominant H2, so use odd
                # lower-harmonic energy to decide that one narrow ambiguity;
                # unrelated changes and genuine upper notes release normally.
                held = estimate
                held_f0_hz = held.f0_hz
                self._pitch_prior_f0 = None
                self._pitch_prior_override_s = 0.0
                released = estimate_f0(
                    window,
                    sample_rate_hz=self.config.sample_rate_hz,
                    pitch_floor_hz=self.config.pitch_floor_hz,
                    pitch_ceiling_hz=self.config.pitch_ceiling_hz,
                    min_rms=min_rms,
                )
                estimate = released
                if (
                    held.voiced
                    and held_f0_hz is not None
                    and released.voiced
                    and released.f0_hz is not None
                ):
                    octave_ratio = released.f0_hz / held_f0_hz
                    if (
                        PITCH_OCTAVE_RATIO_MIN <= octave_ratio <= PITCH_OCTAVE_RATIO_MAX
                        and has_lower_octave_spectral_support(
                            window,
                            sample_rate_hz=self.config.sample_rate_hz,
                            lower_f0_hz=held_f0_hz,
                        )
                    ):
                        self._pitch_spectral_conflict_f0 = held_f0_hz
                        self._pitch_spectral_conflict_s = 0.0
                        # The old display hold ends absolutely here. The free
                        # value is visible but remains ambiguous while spectral
                        # evidence still supports the lower candidate.
                        estimate = replace(released, prior_override=True)
        elif not estimate.prior_override:
            self._pitch_prior_override_s = 0.0
        if estimate.voiced and estimate.f0_hz is not None:
            # Two-tier voicing acceptance (see PITCH_STANDALONE_CONFIDENCE):
            # a moderate-confidence frame is only accepted when it agrees with
            # the trusted context — the median of recent standalone-confidence
            # pitches — and is otherwise demoted to unvoiced: an honest gap
            # instead of a breath/sibilant frame spiking the gauge at
            # 300-600 Hz. Standalone frames refresh the context; moderate
            # frames never do (hearsay must not compound into a chain).
            standalone = estimate.confidence >= PITCH_STANDALONE_CONFIDENCE
            # A partial deque is not a quorum: the median of a split pair
            # (say 170 and a junk 500) lands BETWEEN registers (335) and
            # accepts junk that agrees with neither anchor. Until all three
            # anchors have spoken, moderate frames stand on confidence alone.
            anchor = (
                float(np.median(self._pitch_trusted_f0s))
                if len(self._pitch_trusted_f0s) == PITCH_CONTEXT_ANCHORS
                else None
            )
            ratio = estimate.f0_hz / anchor if anchor is not None else None
            accepted = standalone or (
                ratio is not None and 1.0 / PITCH_CONTEXT_MARGIN <= ratio <= PITCH_CONTEXT_MARGIN
            )
            # Ambiguous free-release values can be high-confidence, but they
            # are explicitly not trusted acoustic decisions and must never
            # replace the anchors that corroborate later breathy speech.
            if accepted and standalone and not estimate.prior_override:
                self._pitch_trusted_f0s.append(estimate.f0_hz)
            if not accepted:
                estimate = PitchEstimate(
                    None,
                    estimate.confidence,
                    # An ambiguous estimate still proves acoustic voicing.
                    # Hide its uncorroborated F0 (so it cannot spike the gauge),
                    # but preserve voiced=True for rolling `% voiced`.
                    estimate.prior_override,
                    estimate.window_duration_s,
                    prior_override=estimate.prior_override,
                )
        if estimate.voiced:
            if estimate.f0_hz is not None:
                self._pitch_prior_f0 = estimate.f0_hz
            self._pitch_prior_silence_s = 0.0
        else:
            # Silence accounting must not be gated on the prior still being
            # set: a release can null the prior while trusted anchors live
            # (the released frame's free re-estimate demotes or reads
            # unvoiced), and a gated counter then froze — the anchors
            # survived ANY silence and accepted moderate frames across
            # phrase boundaries against minutes-old context.
            self._pitch_prior_silence_s += self.config.packet_duration_s
            if self._pitch_prior_silence_s > PITCH_PRIOR_MAX_SILENCE_S:
                self._pitch_prior_f0 = None
                self._pitch_prior_override_s = 0.0
                self._pitch_spectral_conflict_f0 = None
                self._pitch_trusted_f0s.clear()
        return estimate

    def _frame_metrics(
        self,
        timestamp_s: float,
        levels: LevelMetrics,
        pitch: PitchEstimate | None,
    ) -> RealtimeFrameMetrics:
        if pitch is None:
            return RealtimeFrameMetrics(
                timestamp_s=timestamp_s,
                duration_s=self.config.packet_duration_s,
                voiced=False,
                confidence="unavailable",
                reasons=("final_only",),
                rms_dbfs=levels.rms_dbfs,
                peak_dbfs=levels.peak_dbfs,
                clipping_fraction=levels.clipping_fraction,
            )
        reasons: list[RealtimeReasonCode] = ["live_preview"]
        if pitch.prior_override and pitch.voiced:
            # The display may receive either the temporarily held contextual
            # F0 or the free release value, but the unresolved continuity /
            # spectral conflict keeps both out of observed-pitch tallies. An
            # unvoiced frame is not a pitch disagreement — it reports
            # insufficient_signal below, never pitch_ambiguous.
            reasons.append("pitch_ambiguous")
        if levels.clipping_fraction > 0:
            reasons.append("clipping_detected")
        if not pitch.voiced:
            reasons.append("insufficient_signal")
        return RealtimeFrameMetrics(
            timestamp_s=timestamp_s,
            duration_s=self.config.packet_duration_s,
            voiced=pitch.voiced,
            confidence=_confidence_label(pitch.confidence, pitch.voiced),
            reasons=tuple(reasons),
            f0_hz=pitch.f0_hz,
            rms_dbfs=levels.rms_dbfs,
            peak_dbfs=levels.peak_dbfs,
            clipping_fraction=levels.clipping_fraction,
        )

    def _rolling_metrics_if_enabled(
        self,
        timestamp_s: float,
        pitch: PitchEstimate | None,
    ) -> RealtimeRollingMetrics | None:
        if "rolling_pitch" not in self.config.enabled_metrics:
            return None
        if pitch is None:
            return self._rolling_pitch.rolling_metrics()
        self._rolling_pitch.add(timestamp_s, pitch)
        return self._rolling_pitch.rolling_metrics()

    def _sibilants_if_enabled(
        self,
        end_sample: int,
        pitch: PitchEstimate | None,
    ) -> RealtimeSibilantEstimate | None:
        if "sibilants" not in self.config.enabled_metrics:
            return None
        frame = self._buffer.window_ending_at(end_sample, SIBILANT_FRAME_S)
        start_sample = max(0, end_sample - len(frame))
        start_time_s = start_sample / self.config.sample_rate_hz
        # The voicing veto must come from the 25 ms this frame actually
        # covers: the 80 ms pitch window still reads voiced for tens of ms
        # after a vowel ends, which silently deleted the onset of every
        # post-vowel /s/ (and dropped short word-final ones entirely). The
        # pitch estimate supplies the candidate period; the frame itself must
        # corroborate it before the veto applies.
        is_voiced = (
            pitch is not None
            and pitch.voiced
            and pitch.f0_hz is not None
            and frame_periodicity_at(
                frame,
                sample_rate_hz=self.config.sample_rate_hz,
                f0_hz=pitch.f0_hz,
            )
            >= FRAME_PERIODICITY_VOICED_THRESHOLD
        )
        self._sibilants.add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)
        return self._sibilants.metrics()

    def _quality_if_enabled(self, end_sample: int) -> RealtimeQualityEstimate | None:
        if "quality" not in self.config.enabled_metrics:
            return None
        return estimate_live_quality(
            self._buffer.window_ending_at(end_sample, QUALITY_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
        )

    def _resonance_if_enabled(
        self,
        hop_samples: np.ndarray,
    ) -> RealtimeResonanceEstimate | None:
        if self._resonance is None or self._decimator is None:
            return None
        # Decimate this hop's native samples to 16 kHz once (the decimator
        # carries state across hops, so the stream is seamless) and feed the
        # accumulator, which LPC-analyzes each new sub-frame exactly once.
        # Contiguity contract: ``hop_samples`` spans exactly one scheduler hop
        # (the scheduler's hop IS packet_duration_s, and the frame window uses
        # the same round()), so consecutive calls hand the stateful decimator
        # contiguous, non-overlapping samples. Feeding it an overlapping window
        # would corrupt its carried FIR/read-head state.
        self._resonance.add_samples(
            self._decimator.process(hop_samples),
            min_rms=self._voicing_min_rms(),
        )
        return self._resonance.metrics()

    def _exercise_score(
        self,
        timestamp_s: float,
        frame: RealtimeFrameMetrics,
        resonance: RealtimeResonanceEstimate | None,
    ) -> ExerciseFrameScore | None:
        if self.config.exercise is None:
            return None
        return score_exercise_frame(
            self.config.exercise,
            timestamp_s=timestamp_s,
            voiced=frame.voiced,
            pitch_ambiguous="pitch_ambiguous" in frame.reasons,
            f0_hz=frame.f0_hz,
            formant_dispersion_hz=(
                resonance.formant_dispersion_hz if resonance is not None else None
            ),
        )


def _input_metrics_from_levels(
    levels: LevelMetrics,
    *,
    sample_rate_hz: int,
) -> RealtimeInputMetrics:
    return RealtimeInputMetrics(
        sample_count=levels.sample_count,
        duration_s=levels.sample_count / sample_rate_hz,
        rms=levels.rms,
        peak=levels.peak,
        clipping_fraction=levels.clipping_fraction,
        is_silence=levels.is_silence,
    )


def _metric_enabled(config: RealtimeConfig, *names: str) -> bool:
    return any(name in config.enabled_metrics for name in names)


def _confidence_label(confidence: float, voiced: bool) -> RealtimeConfidenceLabel:
    if not voiced:
        return "unavailable"
    if confidence >= 0.70:
        return "high"
    if confidence >= 0.40:
        return "moderate"
    return "low"
