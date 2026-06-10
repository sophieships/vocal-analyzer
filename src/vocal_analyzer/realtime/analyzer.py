"""Realtime engine orchestrator with no web or browser dependencies."""

from __future__ import annotations

import time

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
from vocal_analyzer.realtime.pitch import PitchEstimate, estimate_f0
from vocal_analyzer.realtime.quality import estimate_live_quality
from vocal_analyzer.realtime.resonance import estimate_live_resonance
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer
from vocal_analyzer.realtime.rolling_stats import RollingPitchStats
from vocal_analyzer.realtime.sibilants import (
    StreamingSibilantAccumulator,
    sibilant_candidate_from_samples,
)

PITCH_WINDOW_S = 0.080
QUALITY_WINDOW_S = 0.120
RESONANCE_WINDOW_S = 0.300
SIBILANT_FRAME_S = 0.025


class StreamingAnalyzer:
    """Coordinate realtime preview modules over incoming mono PCM samples."""

    def __init__(self, config: RealtimeConfig | None = None) -> None:
        self.config = RealtimeConfig() if config is None else config
        # Voicing level gate as linear RMS: steady room noise (fans, HVAC) is
        # periodic enough to pass the autocorrelation confidence gate, so the
        # pitch and resonance estimators also require at least this much
        # signal before a frame may read as voiced.
        self._min_voiced_rms = max(1e-4, 10.0 ** (self.config.min_level_dbfs / 20.0))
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
        self._sibilants = StreamingSibilantAccumulator(
            sample_rate_hz=self.config.sample_rate_hz,
            window_duration_s=self.config.rolling_window_s,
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
            input_metrics = _input_metrics_from_levels(
                levels,
                sample_rate_hz=sample_rate_hz,
            )
            pitch = self._estimate_pitch_if_enabled(end_sample)
            frame = self._frame_metrics(position.timestamp_s, levels, pitch)
            rolling = self._rolling_metrics_if_enabled(position.timestamp_s, pitch)
            sibilants = self._sibilants_if_enabled(end_sample)
            quality = self._quality_if_enabled(end_sample)
            resonance = self._resonance_if_enabled(end_sample)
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

    def _estimate_pitch_if_enabled(self, end_sample: int) -> PitchEstimate | None:
        if not _metric_enabled(self.config, "pitch", "rolling_pitch"):
            return None
        return estimate_f0(
            self._buffer.window_ending_at(end_sample, PITCH_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
            pitch_floor_hz=self.config.pitch_floor_hz,
            pitch_ceiling_hz=self.config.pitch_ceiling_hz,
            min_rms=self._min_voiced_rms,
        )

    def _frame_metrics(
        self,
        timestamp_s: float,
        levels,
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

    def _sibilants_if_enabled(self, end_sample: int) -> RealtimeSibilantEstimate | None:
        if "sibilants" not in self.config.enabled_metrics:
            return None
        frame = self._buffer.window_ending_at(end_sample, SIBILANT_FRAME_S)
        start_sample = max(0, end_sample - len(frame))
        start_time_s = start_sample / self.config.sample_rate_hz
        candidate = sibilant_candidate_from_samples(
            frame,
            sample_rate_hz=self.config.sample_rate_hz,
            start_time_s=start_time_s,
        )
        self._sibilants.add_decision(
            start_time_s=start_time_s,
            end_time_s=start_time_s + (len(frame) / self.config.sample_rate_hz),
            candidate=candidate,
        )
        return self._sibilants.metrics()

    def _quality_if_enabled(self, end_sample: int) -> RealtimeQualityEstimate | None:
        if "quality" not in self.config.enabled_metrics:
            return None
        return estimate_live_quality(
            self._buffer.window_ending_at(end_sample, QUALITY_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
        )

    def _resonance_if_enabled(self, end_sample: int) -> RealtimeResonanceEstimate | None:
        if "resonance" not in self.config.enabled_metrics:
            return None
        return estimate_live_resonance(
            self._buffer.window_ending_at(end_sample, RESONANCE_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
            min_rms=self._min_voiced_rms,
        )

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
