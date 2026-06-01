"""Rolling and session-level realtime pitch summaries."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import isfinite

import numpy as np

from vocal_analyzer.realtime.models import (
    RealtimeConfidenceLabel,
    RealtimeReasonCode,
    RealtimeRollingMetrics,
)
from vocal_analyzer.realtime.pitch import PitchEstimate


@dataclass(frozen=True)
class PitchFrame:
    """One timestamped preview pitch frame for rolling summaries."""

    timestamp_s: float
    f0_hz: float | None
    voiced: bool
    confidence: float
    window_duration_s: float


class RollingPitchStats:
    """Maintain rolling-window and expanding-session pitch statistics."""

    def __init__(self, *, window_duration_s: float, min_voiced_frames: int = 3) -> None:
        if not isfinite(window_duration_s) or window_duration_s <= 0:
            raise ValueError("window_duration_s must be finite and positive")
        if (
            isinstance(min_voiced_frames, bool)
            or not isinstance(min_voiced_frames, int)
            or min_voiced_frames <= 0
        ):
            raise ValueError("min_voiced_frames must be a positive integer")
        self.window_duration_s = float(window_duration_s)
        self.min_voiced_frames = min_voiced_frames
        self._frames: deque[PitchFrame] = deque()
        self._session_total_frames = 0
        self._session_voiced_f0: list[float] = []
        self._session_confidences: list[float] = []
        self._first_timestamp_s: float | None = None
        self._last_timestamp_s: float | None = None
        self._last_window_duration_s: float | None = None

    @property
    def rolling_frame_count(self) -> int:
        return len(self._frames)

    @property
    def session_frame_count(self) -> int:
        return self._session_total_frames

    @property
    def session_duration_s(self) -> float:
        if self._first_timestamp_s is None or self._last_timestamp_s is None:
            return 0.0
        return max(0.0, self._last_timestamp_s - self._first_timestamp_s)

    def add(self, timestamp_s: float, estimate: PitchEstimate) -> None:
        """Add one preview pitch estimate at a monotonic frame timestamp."""
        frame = self._frame_from_estimate(timestamp_s, estimate)
        if self._last_timestamp_s is not None and frame.timestamp_s < self._last_timestamp_s:
            raise ValueError("timestamp_s must be monotonic")

        if self._first_timestamp_s is None:
            self._first_timestamp_s = frame.timestamp_s
        self._last_timestamp_s = frame.timestamp_s
        self._last_window_duration_s = frame.window_duration_s

        self._frames.append(frame)
        self._session_total_frames += 1
        self._session_confidences.append(frame.confidence)
        if frame.voiced and frame.f0_hz is not None:
            self._session_voiced_f0.append(frame.f0_hz)
        self._trim_expired(frame.timestamp_s)

    def rolling_metrics(self) -> RealtimeRollingMetrics:
        """Return stats for frames inside the trailing window."""
        return _summarize_frames(
            tuple(self._frames),
            window_duration_s=self.window_duration_s,
            min_voiced_frames=self.min_voiced_frames,
            success_reasons=("trailing_window",),
        )

    def session_metrics(self) -> RealtimeRollingMetrics:
        """Return stats for every frame accepted by this tracker."""
        duration_s = self.session_duration_s
        if self._last_window_duration_s is not None:
            duration_s = max(duration_s, self._last_window_duration_s)
        if duration_s <= 0:
            duration_s = self.window_duration_s
        return _summarize_values(
            self._session_voiced_f0,
            total_frames=self._session_total_frames,
            confidences=self._session_confidences,
            window_duration_s=duration_s,
            min_voiced_frames=self.min_voiced_frames,
            success_reasons=("live_preview",),
        )

    def _frame_from_estimate(self, timestamp_s: float, estimate: PitchEstimate) -> PitchFrame:
        if not isfinite(timestamp_s) or timestamp_s < 0:
            raise ValueError("timestamp_s must be finite and non-negative")
        confidence = float(estimate.confidence)
        if not isfinite(confidence) or not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        window_duration_s = float(estimate.window_duration_s)
        if not isfinite(window_duration_s) or window_duration_s <= 0:
            raise ValueError("window_duration_s must be finite and positive")
        voiced = bool(estimate.voiced)
        f0_hz = estimate.f0_hz
        if voiced:
            if f0_hz is None:
                raise ValueError("voiced estimates must include f0_hz")
            f0_hz = float(f0_hz)
            if not isfinite(f0_hz) or f0_hz <= 0:
                raise ValueError("f0_hz must be finite and positive")
        else:
            f0_hz = None
        return PitchFrame(
            timestamp_s=float(timestamp_s),
            f0_hz=f0_hz,
            voiced=voiced,
            confidence=confidence,
            window_duration_s=window_duration_s,
        )

    def _trim_expired(self, latest_timestamp_s: float) -> None:
        cutoff_s = latest_timestamp_s - self.window_duration_s
        while self._frames and self._frames[0].timestamp_s < cutoff_s:
            self._frames.popleft()


def _summarize_frames(
    frames: tuple[PitchFrame, ...],
    *,
    window_duration_s: float,
    min_voiced_frames: int,
    success_reasons: tuple[RealtimeReasonCode, ...],
) -> RealtimeRollingMetrics:
    voiced_f0 = [frame.f0_hz for frame in frames if frame.voiced and frame.f0_hz is not None]
    confidences = [frame.confidence for frame in frames]
    return _summarize_values(
        voiced_f0,
        total_frames=len(frames),
        confidences=confidences,
        window_duration_s=window_duration_s,
        min_voiced_frames=min_voiced_frames,
        success_reasons=success_reasons,
    )


def _summarize_values(
    voiced_f0_hz: list[float],
    *,
    total_frames: int,
    confidences: list[float],
    window_duration_s: float,
    min_voiced_frames: int,
    success_reasons: tuple[RealtimeReasonCode, ...],
) -> RealtimeRollingMetrics:
    if total_frames == 0:
        return RealtimeRollingMetrics(
            window_duration_s=window_duration_s,
            confidence="unavailable",
            reasons=("warming_up",),
        )

    percentage_voiced = round(len(voiced_f0_hz) / total_frames, 3)
    if len(voiced_f0_hz) < min_voiced_frames:
        return RealtimeRollingMetrics(
            window_duration_s=window_duration_s,
            confidence="unavailable",
            reasons=("insufficient_voiced_frames",),
            percentage_voiced=percentage_voiced,
        )

    values = np.asarray(voiced_f0_hz, dtype=np.float64)
    p5, p25, median, p75, p95 = (float(v) for v in np.percentile(values, [5, 25, 50, 75, 95]))
    pitch_mean = float(np.mean(values))
    pitch_std = float(np.std(values))
    pitch_dynamism_quotient = pitch_std / pitch_mean if pitch_mean > 0 else None

    return RealtimeRollingMetrics(
        window_duration_s=window_duration_s,
        confidence=_confidence_label(percentage_voiced, confidences),
        reasons=success_reasons,
        median_f0_hz=round(median, 1),
        p5_f0_hz=round(p5, 1),
        p25_f0_hz=round(p25, 1),
        p75_f0_hz=round(p75, 1),
        p95_f0_hz=round(p95, 1),
        iqr_f0_hz=round(p75 - p25, 1),
        std_dev_semitones=round(_std_dev_semitones(values), 2),
        pitch_dynamism_quotient=(
            round(pitch_dynamism_quotient, 3)
            if pitch_dynamism_quotient is not None
            else None
        ),
        percentage_voiced=percentage_voiced,
    )


def _std_dev_semitones(voiced_values: np.ndarray) -> float:
    if len(voiced_values) == 0:
        return 0.0
    median_f0 = float(np.median(voiced_values))
    if median_f0 <= 0:
        return 0.0
    semitone_values = 12 * np.log2(voiced_values / median_f0)
    return float(np.std(semitone_values))


def _confidence_label(
    percentage_voiced: float,
    confidences: list[float],
) -> RealtimeConfidenceLabel:
    mean_confidence = float(np.mean(confidences)) if confidences else 0.0
    if percentage_voiced >= 0.75 and mean_confidence >= 0.70:
        return "high"
    if percentage_voiced >= 0.40 and mean_confidence >= 0.45:
        return "moderate"
    return "low"
