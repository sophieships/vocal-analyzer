"""The live LPC pole fit and the peak filter that names three of its poles F1 to F3.

``estimate_frame_formants`` is what the live path (``realtime/resonance.py``)
runs on each voiced 30 ms frame. ``inspect_frame_formants`` runs the same
candidate code and returns every pole with the verdict the ``PeakFilter`` gave
it, for test and debug tooling.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, log, pi
from typing import Literal

import numpy as np

from vocal_analyzer.realtime.pitch import estimate_f0

DEFAULT_FORMANT_CEILING_HZ = 5_500.0
MIN_VOICED_CONFIDENCE = 0.30
MIN_CANDIDATE_FREQUENCY_HZ = 90.0


@dataclass(frozen=True)
class PeakFilter:
    """Which LPC poles count as formant candidates.

    Bandwidth is the conventional pole bandwidth ``B = -fs * ln(r) / pi`` of a
    pole of radius ``r`` at sample rate ``fs``, approximately the -3 dB width of
    a narrow isolated peak (Smith, *Introduction to Digital Filters*, "Bandwidth
    of One Pole"). Both bounds are strict and in that unit. A pole whose
    frequency or bandwidth is not finite is rejected as ``"non_finite"``. Until
    November 2026 this module compared ``B / 2`` against 40..1200, which selects
    exactly the same poles as ``SHIPPED_PEAK_FILTER``.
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
        if not (isfinite(frequency_hz) and isfinite(bandwidth_hz)):
            return "non_finite"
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

# Research API: reached from the tests and the review scripts, never from the live path.
NARROW_PEAK_FILTER = PeakFilter(  # noqa: V107
    "experimental_narrow", min_bandwidth_hz=0.0, max_bandwidth_hz=800.0
)
"""Experimental candidate, not the live path and never stamped on a record.

No floor and an 800 Hz cap (0..400 in the old half-bandwidth unit). The cap was
picked from 800, 1200 and 2400 on one klattwerk sweep (2026-11-05), so that
sweep is tuning data; the harmonic-fixture grid and the one-speaker replay are
separate checks. Remaining reversals are documented in
``docs/science/resonance-estimators.md``.
"""

CandidateVerdict = Literal[
    "accepted",
    "non_finite",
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
    lpc_order: int  # noqa: V107
    formant_ceiling_hz: float
    peak_filter: str
    voiced: bool
    pitch_confidence: float  # noqa: V107
    outcome: FrameOutcome
    candidates: tuple[PoleCandidate, ...]
    formants_hz: tuple[float, float, float] | None


def inspect_frame_formants(  # noqa: V103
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

    Raises ``ValueError`` for a non-positive sample rate, or for a frame that is
    not 1-D or holds fewer samples than the full LPC order at that rate needs
    (38 at 16 kHz), because the fit would then run at a lower order than the
    live path's and describe a different model.
    """
    if sample_rate_hz <= 0:
        raise ValueError("sample_rate_hz must be positive")
    mono = np.asarray(frame, dtype=np.float64)
    min_samples = 2 * (_lpc_order(sample_rate_hz) + 1)
    if mono.ndim != 1 or len(mono) < min_samples:
        raise ValueError(
            f"frame must be a 1-D array of at least {min_samples} samples "
            f"at {sample_rate_hz} Hz; got shape {mono.shape}"
        )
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


def estimate_frame_formants(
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
    order = min(_lpc_order(sample_rate_hz), len(windowed) // 2 - 1)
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


def _lpc_order(sample_rate_hz: int) -> int:
    """The LPC order a full frame at this rate is fitted with (18 at 16 kHz)."""
    return max(8, sample_rate_hz // 1_000 + 2)


def _pole_bandwidth_hz(root: complex, sample_rate_hz: int) -> float:
    """The conventional pole bandwidth ``-fs * ln|root| / pi`` (see ``PeakFilter``)."""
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
