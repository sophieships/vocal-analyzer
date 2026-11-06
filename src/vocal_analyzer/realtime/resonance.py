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

``inspect_frame_formants`` is the diagnostic view of one frame: every LPC pole
with its frequency, bandwidth and the verdict the peak filter gave it. It runs
the same candidate code as the live path, so what it reports is what the live
path selected.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from math import isfinite, log, pi
from typing import Literal

import numpy as np

from vocal_analyzer.realtime.models import RealtimeReasonCode, RealtimeResonanceEstimate
from vocal_analyzer.realtime.pitch import estimate_f0
from vocal_analyzer.realtime.ring_buffer import FrameScheduler, MonoRingBuffer

LIVE_RESONANCE_ESTIMATOR = "live_lpc_f1_f3_v1"

MIN_RESONANCE_WINDOW_S = 0.120
FRAME_DURATION_S = 0.030
HOP_DURATION_S = 0.020
RESONANCE_WINDOW_S = 0.300
DEFAULT_FORMANT_CEILING_HZ = 5_500.0
MIN_VOICED_CONFIDENCE = 0.30
MIN_CANDIDATE_FREQUENCY_HZ = 90.0


@dataclass(frozen=True)
class PeakFilter:
    """Which LPC poles count as formant candidates.

    A pole of radius ``r`` at sample rate ``fs`` has the -3 dB bandwidth
    ``B = -fs * ln(r) / pi`` (Smith, *Introduction to Digital Filters*,
    "Bandwidth of One Pole"; Praat's ``LPC: To Spectrum (slice)`` reports the
    same quantity). Both bounds are strict and in that unit. Until November 2026
    this module compared ``B / 2`` against 40..1200, which selects exactly the
    same poles as ``SHIPPED_PEAK_FILTER``.
    """

    name: str
    min_bandwidth_hz: float
    max_bandwidth_hz: float

    def __post_init__(self) -> None:
        if not isfinite(self.min_bandwidth_hz) or self.min_bandwidth_hz < 0:
            raise ValueError("min_bandwidth_hz must be finite and non-negative")
        if not isfinite(self.max_bandwidth_hz) or self.max_bandwidth_hz <= self.min_bandwidth_hz:
            raise ValueError("max_bandwidth_hz must be finite and above min_bandwidth_hz")

    def verdict(
        self, frequency_hz: float, bandwidth_hz: float, formant_ceiling_hz: float
    ) -> CandidateVerdict:
        if frequency_hz <= MIN_CANDIDATE_FREQUENCY_HZ:
            return "below_frequency_floor"
        if frequency_hz >= formant_ceiling_hz:
            return "above_formant_ceiling"
        if bandwidth_hz <= self.min_bandwidth_hz:
            return "bandwidth_below_floor"
        if bandwidth_hz >= self.max_bandwidth_hz:
            return "bandwidth_above_cap"
        return "accepted"


SHIPPED_PEAK_FILTER = PeakFilter("shipped_v1", min_bandwidth_hz=80.0, max_bandwidth_hz=2_400.0)
"""The filter behind ``live_lpc_f1_f3_v1``.

Autocorrelation LPC over a 30 ms Hamming frame fits a real low formant with a
bandwidth of 40 to 80 Hz at some pitches, so this floor drops it and a broader
pole above takes its slot: the pitch dependence #925 documents.
"""

CandidateVerdict = Literal[
    "accepted",
    "below_frequency_floor",
    "above_formant_ceiling",
    "bandwidth_below_floor",
    "bandwidth_above_cap",
]

FrameOutcome = Literal["formants", "unvoiced", "below_level", "lpc_failed", "too_few_candidates"]


@dataclass(frozen=True)
class PoleCandidate:
    """One positive-frequency LPC pole and what the peak filter made of it."""

    frequency_hz: float
    bandwidth_hz: float
    verdict: CandidateVerdict


@dataclass(frozen=True)
class FrameFormantDiagnostics:
    """Everything one frame's formant pick rests on, for test and debug tooling.

    ``candidates`` lists every positive-frequency pole in frequency order;
    ``formants_hz`` is the first three accepted ones when ``outcome`` is
    ``"formants"``. ``lpc_order`` is 0 when no LPC ran.
    """

    sample_rate_hz: int
    frame_samples: int
    lpc_order: int
    formant_ceiling_hz: float
    peak_filter: str
    voiced: bool
    pitch_confidence: float
    outcome: FrameOutcome
    candidates: tuple[PoleCandidate, ...]
    formants_hz: tuple[float, float, float] | None


def inspect_frame_formants(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float = DEFAULT_FORMANT_CEILING_HZ,
    min_rms: float = 1e-4,
    peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
) -> FrameFormantDiagnostics:
    """Explain one frame's formant pick: voicing, every pole and its verdict.

    The poles are listed even for an unvoiced frame, which the live path would
    not analyze, so a missing estimate can be told apart from a wrong one.
    """
    mono = np.asarray(frame, dtype=np.float64)
    pitch = estimate_f0(mono, sample_rate_hz=sample_rate_hz, min_rms=min_rms)
    voiced = bool(pitch.voiced and pitch.confidence >= MIN_VOICED_CONFIDENCE)
    outcome, order, candidates = _frame_candidates(
        mono,
        sample_rate_hz=sample_rate_hz,
        formant_ceiling_hz=formant_ceiling_hz,
        min_rms=min_rms,
        peak_filter=peak_filter,
    )
    if outcome != "below_level" and not voiced:
        outcome = "unvoiced"
    return FrameFormantDiagnostics(
        sample_rate_hz=sample_rate_hz,
        frame_samples=len(mono),
        lpc_order=order,
        formant_ceiling_hz=formant_ceiling_hz,
        peak_filter=peak_filter.name,
        voiced=voiced,
        pitch_confidence=float(pitch.confidence),
        outcome=outcome,
        candidates=candidates,
        formants_hz=_first_three_accepted(candidates) if outcome == "formants" else None,
    )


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
    return _estimate_frame_formants(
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


def _estimate_frame_formants(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float,
    min_rms: float = 1e-4,
    peak_filter: PeakFilter = SHIPPED_PEAK_FILTER,
) -> tuple[float, float, float] | None:
    outcome, _order, candidates = _frame_candidates(
        frame,
        sample_rate_hz=sample_rate_hz,
        formant_ceiling_hz=formant_ceiling_hz,
        min_rms=min_rms,
        peak_filter=peak_filter,
    )
    if outcome != "formants":
        return None
    return _first_three_accepted(candidates)


def _frame_candidates(
    frame: np.ndarray,
    *,
    sample_rate_hz: int,
    formant_ceiling_hz: float,
    min_rms: float,
    peak_filter: PeakFilter,
) -> tuple[FrameOutcome, int, tuple[PoleCandidate, ...]]:
    """LPC-fit one frame and judge every positive-frequency pole.

    Returns the outcome, the LPC order used (0 when none ran) and the poles in
    frequency order. The outcome is ``"formants"`` only when at least three
    poles were accepted.
    """
    centered = frame - float(np.mean(frame))
    if float(np.sqrt(np.mean(np.square(centered)))) <= max(min_rms, 1e-4):
        return "below_level", 0, ()
    emphasized = np.append(centered[0], centered[1:] - (0.97 * centered[:-1]))
    windowed = emphasized * np.hamming(len(emphasized))
    order = min(max(8, sample_rate_hz // 1_000 + 2), len(windowed) // 2 - 1)
    if order < 3:
        return "lpc_failed", order, ()
    coeffs = _lpc_coefficients(windowed, order)
    if coeffs is None:
        return "lpc_failed", order, ()
    candidates: list[PoleCandidate] = []
    for root in np.roots(coeffs):
        if np.imag(root) <= 0:
            continue
        frequency_hz = float(np.angle(root) * sample_rate_hz / (2.0 * pi))
        bandwidth_hz = _pole_bandwidth_hz(root, sample_rate_hz)
        verdict = peak_filter.verdict(frequency_hz, bandwidth_hz, formant_ceiling_hz)
        candidates.append(PoleCandidate(frequency_hz, bandwidth_hz, verdict))
    candidates.sort(key=lambda candidate: candidate.frequency_hz)
    accepted = sum(1 for candidate in candidates if candidate.verdict == "accepted")
    return ("formants" if accepted >= 3 else "too_few_candidates"), order, tuple(candidates)


def _pole_bandwidth_hz(root: complex, sample_rate_hz: int) -> float:
    """The -3 dB bandwidth of an LPC pole: ``-fs * ln|root| / pi`` (see ``PeakFilter``)."""
    return -sample_rate_hz * log(abs(root)) / pi


def _first_three_accepted(candidates: tuple[PoleCandidate, ...]) -> tuple[float, float, float]:
    accepted = [c.frequency_hz for c in candidates if c.verdict == "accepted"]
    return accepted[0], accepted[1], accepted[2]


def _lpc_coefficients(samples: np.ndarray, order: int) -> np.ndarray | None:
    autocorr = np.correlate(samples, samples, mode="full")[len(samples) - 1 : len(samples) + order]
    if len(autocorr) <= order or autocorr[0] <= 0:
        return None
    error = float(autocorr[0])
    coeffs = np.zeros(order + 1, dtype=np.float64)
    coeffs[0] = 1.0
    for index in range(1, order + 1):
        acc = float(autocorr[index] + np.dot(coeffs[1:index], autocorr[index - 1 : 0 : -1]))
        reflection = -acc / error
        if not isfinite(reflection) or abs(reflection) >= 1.0:
            return None
        previous = coeffs.copy()
        coeffs[index] = reflection
        coeffs[1:index] = previous[1:index] + reflection * previous[index - 1 : 0 : -1]
        error *= 1.0 - (reflection * reflection)
        if error <= 1e-12 or not isfinite(error):
            return None
    return coeffs


def _formant_dispersion(f1: float, f2: float, f3: float) -> float:
    indices = np.array([1.0, 2.0, 3.0], dtype=np.float64)
    values = np.array([f1, f2, f3], dtype=np.float64)
    slope, _intercept = np.polyfit(indices, values, deg=1)
    return float(slope)


def _unavailable(reason: RealtimeReasonCode) -> RealtimeResonanceEstimate:
    return RealtimeResonanceEstimate(confidence="unavailable", reasons=(reason,))
