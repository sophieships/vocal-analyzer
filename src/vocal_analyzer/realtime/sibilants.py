"""Streaming sibilant candidate accumulation for realtime previews."""

from __future__ import annotations

from collections import deque
from math import isfinite

import numpy as np

from vocal_analyzer.engine.sibilants import (
    MIN_SAMPLE_RATE_HZ,
    SibilantCandidateFrame,
    aggregate_sibilant_segments,
    build_sibilant_frame_view,
    decide_sibilant_candidate_frame,
    form_sibilant_segments,
)
from vocal_analyzer.realtime.models import RealtimeReasonCode, RealtimeSibilantEstimate


class StreamingSibilantAccumulator:
    """Accumulate frame-level sibilant decisions over a trailing window."""

    def __init__(self, *, sample_rate_hz: int, window_duration_s: float = 1.0) -> None:
        if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int):
            raise ValueError("sample_rate_hz must be an integer")
        if sample_rate_hz <= 0:
            raise ValueError("sample_rate_hz must be positive")
        if not isfinite(window_duration_s) or window_duration_s <= 0:
            raise ValueError("window_duration_s must be finite and positive")
        self.sample_rate_hz = sample_rate_hz
        self.window_duration_s = float(window_duration_s)
        self._frame_windows: deque[tuple[float, float]] = deque()
        self._candidate_frames: deque[SibilantCandidateFrame] = deque()
        # Monotonic queue of (frame end, high-band power). Its head is the
        # loudest spectral frame still inside the trailing window, so each new
        # decision gets the relative-dB attenuation gate used by batch analysis
        # without rescanning the whole window.
        self._peak_high_powers: deque[tuple[float, float]] = deque()
        self._last_start_time_s: float | None = None
        self._cached_metrics: RealtimeSibilantEstimate | None = None

    @property
    def frame_count(self) -> int:
        return len(self._frame_windows)

    @property
    def candidate_count(self) -> int:
        return len(self._candidate_frames)

    def add_decision(
        self,
        *,
        start_time_s: float,
        end_time_s: float,
        candidate: SibilantCandidateFrame | None,
    ) -> None:
        """Add one frame decision and advance the trailing window."""
        start_time_s = _validate_time("start_time_s", start_time_s)
        end_time_s = _validate_time("end_time_s", end_time_s)
        _validate_decision_window(
            start_time_s,
            end_time_s,
            last_start_time_s=self._last_start_time_s,
        )
        self._last_start_time_s = start_time_s

        was_warming_up = not self._frame_windows
        candidates_changed = candidate is not None
        if candidate is not None:
            _validate_candidate_matches_frame(candidate, start_time_s, end_time_s)
            self._candidate_frames.append(candidate)
        self._frame_windows.append((start_time_s, end_time_s))
        candidates_changed = self._trim_expired(end_time_s) or candidates_changed
        if was_warming_up or candidates_changed:
            self._cached_metrics = None

    def add_candidate(self, candidate: SibilantCandidateFrame) -> None:
        """Add a candidate frame using its embedded timing."""
        self.add_decision(
            start_time_s=candidate.start_time,
            end_time_s=candidate.end_time,
            candidate=candidate,
        )

    def add_samples(
        self,
        frame: np.ndarray,
        *,
        start_time_s: float,
        voiced_times: np.ndarray | None = None,
    ) -> SibilantCandidateFrame | None:
        """Classify and atomically add one raw frame to the trailing window.

        Timing is validated before rolling peak state changes, so a rejected
        out-of-order frame cannot influence later decisions. ``voiced_times``
        is optional for callers that do not own live voicing context.
        """
        validated_start = _validate_time("start_time_s", start_time_s)
        samples = np.asarray(frame, dtype=np.float64)
        end_time_s = validated_start + (len(samples) / self.sample_rate_hz)
        _validate_decision_window(
            validated_start,
            end_time_s,
            last_start_time_s=self._last_start_time_s,
        )
        candidate = None
        if self.sample_rate_hz >= MIN_SAMPLE_RATE_HZ:
            view = build_sibilant_frame_view(
                samples,
                float(self.sample_rate_hz),
                start_time_s=validated_start,
            )
            if view is not None:
                self._track_high_power(view.end_time, view.high_power)
                candidate = decide_sibilant_candidate_frame(
                    view,
                    peak_high_power=self._peak_high_powers[0][1],
                    voiced_times=np.array([]) if voiced_times is None else voiced_times,
                )
        self.add_decision(
            start_time_s=validated_start,
            end_time_s=end_time_s,
            candidate=candidate,
        )
        return candidate

    def metrics(self) -> RealtimeSibilantEstimate:
        """Return the current rolling sibilant estimate."""
        if self._cached_metrics is not None:
            return self._cached_metrics
        if self.sample_rate_hz < MIN_SAMPLE_RATE_HZ:
            metrics = _unavailable("insufficient_signal")
        elif not self._frame_windows:
            metrics = _unavailable("warming_up")
        else:
            segments = form_sibilant_segments(list(self._candidate_frames))
            result = aggregate_sibilant_segments(segments, method="energy")
            if result is None:
                metrics = _unavailable("insufficient_signal")
            else:
                # One or two sibilant segments in the trailing window are
                # anecdotal — a single /s/ or a transient noise burst — so the
                # rolling preview stays "low". Three or more corroborating
                # segments make a stable spectral aggregate, which is the point
                # this heuristic preview earns "moderate". This only labels
                # confidence; it never gates a segment out.
                metrics = RealtimeSibilantEstimate(
                    confidence="moderate" if result.segment_count >= 3 else "low",
                    reasons=("trailing_window",),
                    center_of_gravity_hz=result.center_of_gravity_hz,
                    spread_hz=result.spread_hz,
                    skewness=result.skewness,
                    kurtosis=result.kurtosis,
                    segment_count=result.segment_count,
                    total_duration_s=result.total_duration_s,
                )
        self._cached_metrics = metrics
        return metrics

    def _trim_expired(self, latest_end_time_s: float) -> bool:
        """Trim trailing state and report whether aggregate inputs changed."""
        cutoff_s = latest_end_time_s - self.window_duration_s
        while self._frame_windows and self._frame_windows[0][1] < cutoff_s:
            self._frame_windows.popleft()
        candidates_changed = False
        while self._candidate_frames and self._candidate_frames[0].end_time < cutoff_s:
            self._candidate_frames.popleft()
            candidates_changed = True
        while self._peak_high_powers and self._peak_high_powers[0][0] < cutoff_s:
            self._peak_high_powers.popleft()
        return candidates_changed

    def _track_high_power(self, end_time_s: float, high_power: float) -> None:
        cutoff_s = end_time_s - self.window_duration_s
        while self._peak_high_powers and self._peak_high_powers[0][0] < cutoff_s:
            self._peak_high_powers.popleft()
        while self._peak_high_powers and self._peak_high_powers[-1][1] <= high_power:
            self._peak_high_powers.pop()
        self._peak_high_powers.append((end_time_s, high_power))


def sibilant_candidate_from_samples(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    start_time_s: float,
    peak_high_power: float | None = None,
    voiced_times: np.ndarray | None = None,
) -> SibilantCandidateFrame | None:
    """Classify one raw frame into a reusable sibilant candidate decision."""
    if sample_rate_hz < MIN_SAMPLE_RATE_HZ:
        return None
    view = build_sibilant_frame_view(
        np.asarray(frame, dtype=np.float64),
        float(sample_rate_hz),
        start_time_s=start_time_s,
    )
    if view is None:
        return None
    return decide_sibilant_candidate_frame(
        view,
        peak_high_power=view.high_power if peak_high_power is None else peak_high_power,
        voiced_times=np.array([]) if voiced_times is None else voiced_times,
    )


def _unavailable(reason: RealtimeReasonCode) -> RealtimeSibilantEstimate:
    return RealtimeSibilantEstimate(
        confidence="unavailable",
        reasons=(reason,),
        segment_count=0,
        total_duration_s=0.0,
    )


def _validate_time(name: str, value: float) -> float:
    numeric = float(value)
    if not isfinite(numeric) or numeric < 0:
        raise ValueError(f"{name} must be finite and non-negative")
    return numeric


def _validate_decision_window(
    start_time_s: float,
    end_time_s: float,
    *,
    last_start_time_s: float | None,
) -> None:
    if end_time_s <= start_time_s:
        raise ValueError("end_time_s must be greater than start_time_s")
    if last_start_time_s is not None and start_time_s < last_start_time_s:
        raise ValueError("start_time_s must be monotonic")


def _validate_candidate_matches_frame(
    candidate: SibilantCandidateFrame,
    start_time_s: float,
    end_time_s: float,
) -> None:
    if abs(candidate.start_time - start_time_s) > 1e-9:
        raise ValueError("candidate start_time must match start_time_s")
    if abs(candidate.end_time - end_time_s) > 1e-9:
        raise ValueError("candidate end_time must match end_time_s")
