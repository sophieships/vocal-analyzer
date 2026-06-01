"""Realtime engine orchestrator with no web or browser dependencies."""

from __future__ import annotations

import time

import numpy as np

from vocal_analyzer.realtime.levels import compute_level_metrics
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

        started = time.perf_counter()
        levels = compute_level_metrics(mono)
        input_metrics = RealtimeInputMetrics(
            sample_count=len(mono),
            duration_s=len(mono) / sample_rate_hz,
            rms=levels.rms,
            peak=levels.peak,
            clipping_fraction=levels.clipping_fraction,
            is_silence=levels.is_silence,
        )
        self._buffer.append(mono, timestamp_s=timestamp_s)
        positions = self._scheduler.accept(len(mono), timestamp_s=timestamp_s)

        packets: list[RealtimePacket] = []
        for position in positions:
            frame_started = time.perf_counter()
            pitch = self._estimate_pitch_if_enabled()
            frame = self._frame_metrics(position.timestamp_s, levels, pitch)
            rolling = self._rolling_metrics_if_enabled(position.timestamp_s, pitch)
            sibilants = self._sibilants_if_enabled(position.timestamp_s)
            quality = self._quality_if_enabled()
            resonance = self._resonance_if_enabled()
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
                    status=RealtimeStatus(
                        analysis_latency_ms=round(latency_ms, 3),
                        queue_depth=0,
                    ),
                )
            )
        if packets:
            total_latency_ms = round((time.perf_counter() - started) * 1000.0, 3)
            last = packets[-1]
            packets[-1] = RealtimePacket(
                packet_index=last.packet_index,
                timestamp_s=last.timestamp_s,
                input=last.input,
                frame=last.frame,
                rolling=last.rolling,
                sibilants=last.sibilants,
                quality=last.quality,
                resonance=last.resonance,
                status=RealtimeStatus(analysis_latency_ms=total_latency_ms, queue_depth=0),
            )
        return packets

    def _estimate_pitch_if_enabled(self) -> PitchEstimate | None:
        if not _metric_enabled(self.config, "pitch", "rolling_pitch"):
            return None
        return estimate_f0(
            self._buffer.latest(PITCH_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
            pitch_floor_hz=self.config.pitch_floor_hz,
            pitch_ceiling_hz=self.config.pitch_ceiling_hz,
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
            window_duration_s=pitch.window_duration_s,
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

    def _sibilants_if_enabled(self, timestamp_s: float) -> RealtimeSibilantEstimate | None:
        if "sibilants" not in self.config.enabled_metrics:
            return None
        frame = self._buffer.latest(SIBILANT_FRAME_S)
        start_time_s = max(0.0, timestamp_s - (len(frame) / self.config.sample_rate_hz))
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

    def _quality_if_enabled(self) -> RealtimeQualityEstimate | None:
        if "quality" not in self.config.enabled_metrics:
            return None
        return estimate_live_quality(
            self._buffer.latest(QUALITY_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
        )

    def _resonance_if_enabled(self) -> RealtimeResonanceEstimate | None:
        if "resonance" not in self.config.enabled_metrics:
            return None
        return estimate_live_resonance(
            self._buffer.latest(RESONANCE_WINDOW_S),
            sample_rate_hz=self.config.sample_rate_hz,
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
