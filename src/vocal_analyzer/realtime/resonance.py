"""Experimental live resonance/formant preview estimates.

Two entry points, different roles:

- ``StreamingResonanceAccumulator`` **is the live path.** ``StreamingAnalyzer``
  feeds it the decimated stream and each new 30 ms sub-frame is LPC-analyzed
  exactly once as audio arrives, so the running formant medians update in
  realtime without re-analyzing the whole trailing window per packet.
- ``estimate_live_resonance`` is the whole-window/batch entry point: it
  analyzes one complete trailing window in a single call. It is the offline
  reference the streaming accumulator is validated against, so it is exercised
  by the parity tests rather than by the live packet path. Do not call it from
  the packet path — it re-analyzes the whole window.

Both share the same per-frame formant estimator (``_voiced_frame_formants``)
and median aggregation (``_median_resonance_estimate``), so the batch function
stays a faithful oracle for the streaming one.

The per-frame LPC fit and the peak filter that turns its poles into F1 to F3 are
``realtime/formant_peaks.py``, with ``inspect_frame_formants`` as the
diagnostic view of one frame.
"""

from __future__ import annotations

from collections import deque
from math import isfinite

import numpy as np

from vocal_analyzer.realtime.formant_peaks import (
    DEFAULT_FORMANT_CEILING_HZ,
    MIN_VOICED_CONFIDENCE,
    SHIPPED_PEAK_FILTER,
    PeakFilter,
    estimate_frame_formants,
)
from vocal_analyzer.realtime.models import RealtimeReasonCode, RealtimeResonanceEstimate
from vocal_analyzer.realtime.pitch import estimate_f0
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer

LIVE_RESONANCE_ESTIMATOR = "live_lpc_f1_f3_v1"

MIN_RESONANCE_WINDOW_S = 0.120
FRAME_DURATION_S = 0.030
HOP_DURATION_S = 0.020
RESONANCE_WINDOW_S = 0.300


def estimate_live_resonance(
    samples: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float = DEFAULT_FORMANT_CEILING_HZ,
    min_voiced_frames: int = 3,
    min_rms: float = 1e-4,
    peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
) -> RealtimeResonanceEstimate:
    """Return experimental live resonance values from a trailing voiced window.

    ``min_rms`` is the voicing level gate (linear RMS) shared with the pitch
    estimator, so low-level periodic room noise cannot produce formant rows.
    """
    if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int):
        raise ValueError("sample_rate_hz must be an integer")
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    if not isfinite(formant_ceiling_hz) or formant_ceiling_hz <= 0:
        raise ValueError("formant_ceiling_hz must be finite and positive")
    if not isfinite(min_rms) or min_rms < 0:
        raise ValueError("min_rms must be finite and non-negative")
    if (
        isinstance(min_voiced_frames, bool)
        or not isinstance(min_voiced_frames, int)
        or min_voiced_frames <= 0
    ):
        raise ValueError("min_voiced_frames must be a positive integer")
    mono = np.asarray(samples, dtype=np.float64)
    if mono.ndim != 1:
        raise ValueError("samples must be a mono 1-D array")
    if not np.all(np.isfinite(mono)):
        raise ValueError("samples must be finite")
    if len(mono) / sample_rate_hz < MIN_RESONANCE_WINDOW_S:
        return _unavailable("warming_up")

    frame_size = max(1, round(FRAME_DURATION_S * sample_rate_hz))
    hop_size = max(1, round(HOP_DURATION_S * sample_rate_hz))
    if len(mono) < frame_size:
        return _unavailable("warming_up")

    formant_rows: list[tuple[float, float, float]] = []
    for start in range(0, len(mono) - frame_size + 1, hop_size):
        row = _voiced_frame_formants(
            mono[start : start + frame_size],
            sample_rate_hz=sample_rate_hz,
            formant_ceiling_hz=formant_ceiling_hz,
            min_rms=min_rms,
            peak_filter=peak_filter,
        )
        if row is not None:
            formant_rows.append(row)

    return _median_resonance_estimate(
        formant_rows,
        formant_ceiling_hz=formant_ceiling_hz,
        min_voiced_frames=min_voiced_frames,
    )


def _voiced_frame_formants(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float,
    min_rms: float,
    peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
) -> tuple[float, float, float] | None:
    """Estimate one voiced frame's (F1, F2, F3), or ``None`` if unusable.

    Applies the shared voicing gate (pitch confidence + the ``min_rms`` level
    gate) before the LPC formant pick, so unvoiced or below-speech frames never
    contribute a formant row.
    """
    pitch = estimate_f0(frame, sample_rate_hz=sample_rate_hz, min_rms=min_rms)
    if not pitch.voiced or pitch.confidence < MIN_VOICED_CONFIDENCE:
        return None
    return estimate_frame_formants(
        frame,
        sample_rate_hz=sample_rate_hz,
        formant_ceiling_hz=formant_ceiling_hz,
        min_rms=min_rms,
        peak_filter=peak_filter,
    )


def _median_resonance_estimate(
    formant_rows: list[tuple[float, float, float]],
    *,
    formant_ceiling_hz: float,
    min_voiced_frames: int,
    empty_reason: RealtimeReasonCode = "insufficient_voiced_frames",
) -> RealtimeResonanceEstimate:
    """Median the accumulated per-frame formant rows into one estimate."""
    if len(formant_rows) < min_voiced_frames:
        return _unavailable(empty_reason)
    values = np.asarray(formant_rows, dtype=np.float64)
    f1, f2, f3 = (float(v) for v in np.median(values, axis=0))
    if not (90.0 < f1 < f2 < f3 < formant_ceiling_hz):
        return _unavailable("insufficient_signal")
    dispersion = _formant_dispersion(f1, f2, f3)
    return RealtimeResonanceEstimate(
        confidence="low",
        reasons=("experimental", "trailing_window"),
        f1_median_hz=round(f1, 1),
        f2_median_hz=round(f2, 1),
        f3_median_hz=round(f3, 1),
        formant_dispersion_hz=round(dispersion, 1),
    )


class StreamingResonanceAccumulator:
    """Trailing-window live resonance from per-frame LPC formant estimates.

    Mirrors ``StreamingSibilantAccumulator``: each new 30 ms sub-frame (20 ms
    hop) is LPC-analyzed **exactly once** as audio arrives and its (F1, F2, F3)
    pushed to a deque spanning the same 300 ms horizon; ``metrics`` answers with
    the per-formant median. This replaces re-analyzing the entire trailing
    window on every packet — ~14 sub-frames recomputed per 20 ms, ~13 of them
    identical to the previous packet's.

    It is fed the decimated 16 kHz stream (see ``StreamingDecimator``), so the
    LPC order is ~18 over the 0-8 kHz formant band rather than ~50 over a native
    0-24 kHz band. The accumulator keeps its own sample clock, so callers only
    hand it decimated samples in order; it schedules its own sub-frame grid.

    Not thread-safe; single-owner-thread, like ``StreamingAnalyzer``.
    """

    def __init__(
        self,
        *,
        sample_rate_hz: int,
        window_duration_s: float = RESONANCE_WINDOW_S,
        formant_ceiling_hz: float = DEFAULT_FORMANT_CEILING_HZ,
        min_voiced_frames: int = 3,
        peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
    ) -> None:
        if isinstance(sample_rate_hz, bool) or not isinstance(sample_rate_hz, int):
            raise ValueError("sample_rate_hz must be an integer")
        if sample_rate_hz <= 0:
            raise ValueError("sample_rate_hz must be positive")
        if not isfinite(window_duration_s) or window_duration_s <= 0:
            raise ValueError("window_duration_s must be finite and positive")
        if not isfinite(formant_ceiling_hz) or formant_ceiling_hz <= 0:
            raise ValueError("formant_ceiling_hz must be finite and positive")
        if (
            isinstance(min_voiced_frames, bool)
            or not isinstance(min_voiced_frames, int)
            or min_voiced_frames <= 0
        ):
            raise ValueError("min_voiced_frames must be a positive integer")
        self.sample_rate_hz = sample_rate_hz
        self.window_duration_s = float(window_duration_s)
        self.formant_ceiling_hz = float(formant_ceiling_hz)
        self.min_voiced_frames = min_voiced_frames
        self.peak_filter = peak_filter
        self._frame_size = max(1, round(FRAME_DURATION_S * sample_rate_hz))
        self._buffer = MonoRingBuffer(
            sample_rate_hz=sample_rate_hz,
            max_duration_s=max(window_duration_s, FRAME_DURATION_S, 1.0),
        )
        self._scheduler = FrameScheduler(
            sample_rate_hz=sample_rate_hz,
            hop_duration_s=HOP_DURATION_S,
        )
        # (frame_end_timestamp_s, formant_row_or_None) over the trailing window.
        self._rows: deque[tuple[float, tuple[float, float, float] | None]] = deque()
        self._samples_seen = 0

    @property
    def frame_count(self) -> int:
        return len(self._rows)

    def add_samples(self, samples: np.ndarray, *, min_rms: float = 1e-4) -> None:
        """Feed decimated samples; LPC-analyze each newly completed sub-frame."""
        if not isfinite(min_rms) or min_rms < 0:
            raise ValueError("min_rms must be finite and non-negative")
        mono = np.asarray(samples, dtype=np.float32).ravel()
        if mono.size == 0:
            return
        timestamp_s = self._samples_seen / self.sample_rate_hz
        self._samples_seen += len(mono)
        self._buffer.append(mono, timestamp_s=timestamp_s)
        for position in self._scheduler.accept(len(mono), timestamp_s=timestamp_s):
            end_sample = min(
                position.sample_index + self._scheduler.hop_samples,
                self._buffer.total_samples_written,
            )
            frame = self._buffer.window_ending_at(end_sample, FRAME_DURATION_S)
            if len(frame) < self._frame_size:
                # A full 30 ms sub-frame has not accumulated yet (warming up).
                continue
            row = _voiced_frame_formants(
                np.asarray(frame, dtype=np.float64),
                sample_rate_hz=self.sample_rate_hz,
                formant_ceiling_hz=self.formant_ceiling_hz,
                min_rms=min_rms,
                peak_filter=self.peak_filter,
            )
            self._rows.append((position.timestamp_s, row))
            self._trim_expired(position.timestamp_s)

    def metrics(self) -> RealtimeResonanceEstimate:
        """Median the voiced sub-frames in the trailing window into an estimate."""
        if not self._rows:
            return _unavailable("warming_up")
        voiced_rows = [row for _timestamp_s, row in self._rows if row is not None]
        return _median_resonance_estimate(
            voiced_rows,
            formant_ceiling_hz=self.formant_ceiling_hz,
            min_voiced_frames=self.min_voiced_frames,
        )

    def _trim_expired(self, latest_timestamp_s: float) -> None:
        cutoff_s = latest_timestamp_s - self.window_duration_s
        while self._rows and self._rows[0][0] < cutoff_s:
            self._rows.popleft()


def _formant_dispersion(f1: float, f2: float, f3: float) -> float:
    indices = np.array([1.0, 2.0, 3.0], dtype=np.float64)
    values = np.array([f1, f2, f3], dtype=np.float64)
    slope, _intercept = np.polyfit(indices, values, deg=1)
    return float(slope)


def _unavailable(reason: RealtimeReasonCode) -> RealtimeResonanceEstimate:
    return RealtimeResonanceEstimate(confidence="unavailable", reasons=(reason,))
