"""The outcomes a tied decision of the reference analyzer can give the packet it is in.

``generate_packet_fixtures.py`` stores, with each tie in a committed packet, its
outcomes: for each way the decision can go other than the reference's, the published
fields that then differ from the reference's packet and their values, as one
``{"section.key": value}`` map. The parity tests accept a tied packet that differs from
the reference only when one outcome per tie (or the reference's) explains every
difference together (``packet_fixture.compare_stream``). Each outcome comes from the
reference itself, with the decision forced:

- a rounding tie (``round(x, n)`` with x within its bound of a half step): the
  neighbouring rounded value on the other side of that half step (``other_rounding``);
- a quality valid-bin tie (a bin above 80 Hz whose power is within its bound of zero, so
  ``power > 0`` is undetermined): brightness and slope from the reference's expressions
  with every non-empty subset of the tied bins left out (``valid_bin_values``), rounded;
  where the recomputed value is itself within its bound (``proxy_tolerances``) of a half
  step, also its other rounding. These are the joint outcomes with the same call's
  brightness or slope rounding tie, which can never be applied together with a valid-bin
  outcome since both set the field. A tied bin the reference already leaves out has
  power 0 and no value to put back, so its call has no computed outcomes, and neither
  has one with more than ``MAX_FLIPPED_BINS`` tied bins (the replay set's most is 12);
- a sibilant frame's peak tie (an entry of the trailing peak queue within the two power
  bounds of the new frame's high-band power, so ``_track_high_power``'s ``<=`` is
  undetermined): the estimate after replaying the stream's frames into a fresh
  accumulator that pops each other count of entries the tied comparisons allow at that
  frame (``peak_tie_estimates``). A view, verdict or zero-bin tie that can flip the
  candidate has no computed outcomes;
- an analyzer pitch rounding tie and the standalone confidence: the packet of a rerun of
  the stream in which that ``estimate_f0`` call returns the other rounded F0, or a
  confidence one ulp across 0.75 (``forced_packet``).

Any other tie has no computed outcomes (``None``), and the parity tests fail on it.
``estimate_ties`` and ``score_tie`` name the ties the recorder marks outside the
recorded traces; ``tie_entries`` merges a packet's ties per kind and asserts each
outcome sets only fields the kind feeds (``analyzer_feeds.FEEDS``), and that two ties
whose outcomes set the same field are a quality rounding tie and the valid-bin tie whose
outcomes are their joint ones.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import Any

import numpy as np
import pytest

from tests.test_rust_core.analyzer_feeds import FEEDS, fed
from tests.test_rust_core.pitch_trace import EstimateTrace, trace_estimate_f0
from tests.test_rust_core.quality_trace import (
    QualityTrace,
    proxies_from_bins,
    proxy_tolerances,
    rounding_tie,
)
from tests.test_rust_core.sibilant_trace import trace_view
from vocal_analyzer.realtime import analyzer, pitch, sibilants
from vocal_analyzer.realtime.models import RealtimeConfig

MAX_FLIPPED_BINS = 12
ROUNDING_FIELDS = {
    "quality periodicity rounding": ("quality.periodicity", "periodicity"),
    "quality brightness rounding": ("quality.brightness", "brightness"),
    "quality slope rounding": ("quality.spectral_slope_db_per_octave", "slope"),
}
# One way a tied decision can go: each published field ("section.key", or a section that
# is not an object) that then differs from the reference's packet, with its value.
Outcome = dict[str, Any]
# A tie's outcomes other than the reference's, deduplicated; None where not computed.
Alternatives = list[Outcome]
# Per tied packet index, one entry per tie kind: its kind and alternatives.
Ties = dict[int, list[dict[str, Any]]]
U = 2.0**-53
CONFIDENCE_THRESHOLDS = {
    0.75: "standalone confidence",
    0.70: "high confidence label",
    0.40: "moderate confidence label",
}


def estimate_ties(site: str, trace: EstimateTrace) -> set[str]:
    """One ``estimate_f0`` call's unsettled decisions, and at the analyzer's site the
    confidence comparisons within its tau."""
    ties = {f"{site} pitch: {decision}" for decision in trace.unsettled}
    if site == "analyzer" and trace.result.voiced:
        for threshold, name in CONFIDENCE_THRESHOLDS.items():
            if abs(trace.result.confidence - threshold) <= trace.tolerance:
                ties.add(name)
    return ties


def score_tie(packet: dict[str, Any], tolerance: float) -> bool:
    """A cents error within tau of the exercise's tolerance (no computed alternatives)."""
    score = packet["exercise"]
    if score is None or score["error_unit"] != "cents" or score["error"] is None:
        return False
    return abs(abs(score["error"]) - tolerance) <= 8 * U * abs(score["error"])


# Ties whose outcomes may set a field another tie's outcomes set in the same packet: a
# quality rounding tie and the valid-bin tie of the same call, whose outcomes include
# the joint ones (``quality_alternatives``).
JOINT = {
    frozenset({rounding, "quality valid bins"})
    for rounding in ("quality brightness rounding", "quality slope rounding")
}


def outcome_fields(alternatives: Alternatives | None) -> set[str]:
    return {name for outcome in alternatives or [] for name in outcome}


def tie_entries(
    found: dict[str, list[Alternatives | None]], packet: dict[str, Any]
) -> list[dict[str, Any]]:
    """One entry per tie kind, its calls' outcomes merged. Each field an outcome sets
    must be one the kind feeds in its own packet, and two kinds whose outcomes set the
    same field must be a pair in ``JOINT``."""
    merged = {kind: merge(found[kind]) for kind in sorted(found)}
    for kind, alternatives in merged.items():
        fields = outcome_fields(alternatives)
        assert fields <= fed(FEEDS[kind][0], packet, packet), (kind, alternatives)
        for other, other_alternatives in merged.items():
            shared = fields & outcome_fields(other_alternatives)
            assert other == kind or not shared or {kind, other} in JOINT, (kind, other, shared)
    return [{"kind": kind, "alternatives": alternatives} for kind, alternatives in merged.items()]


def carries(ties: Ties, packets: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Per tie kind in a stream, the fields it carries into later packets."""
    kinds = {tie["kind"] for entries in ties.values() for tie in entries}
    return {kind: sorted(fed(FEEDS[kind][1], packets[0], packets[0])) for kind in sorted(kinds)}


def other_rounding(value: float, ndigits: int) -> float:
    """The rounded value on the other side of the half step nearest ``value``.

    ``quality_trace.rounding_tie`` and ``pitch_trace`` place the tied boundary at
    ``(floor(value * 10**n) + 0.5) / 10**n``; ``round`` gives one of its neighbours.
    """
    scale = 10.0**ndigits
    low = math.floor(value * scale)
    neighbours = {round(low / scale, ndigits), round((low + 1) / scale, ndigits)}
    reference = round(value, ndigits)
    assert reference in neighbours, (value, ndigits)
    (other,) = neighbours - {reference}
    return other


def _add(outcomes: Alternatives, outcome: Outcome) -> None:
    if outcome and outcome not in outcomes:
        outcomes.append(outcome)


def merge(found: list[Alternatives | None]) -> Alternatives | None:
    """One kind's outcomes in a packet; ``None`` when any call has none.

    Two calls of one kind in a packet that both change it would need their joint
    outcomes, which are not computed: the generator asserts there are none.
    """
    if any(alternatives is None for alternatives in found):
        return None
    changing = [alternatives for alternatives in found if alternatives]
    assert len(changing) <= 1, f"several calls of one kind change one packet: {changing}"
    return list(changing[0]) if changing else []


def differing(reference: dict[str, Any], others: Iterable[dict[str, Any]]) -> Alternatives:
    """Each of ``others`` (whole packets) as an outcome: the fields where it differs from
    ``reference``, with its values; outcomes equal to the reference are left out."""
    outcomes: Alternatives = []
    for other in others:
        outcome: Outcome = {}
        for section, value in reference.items():
            if not isinstance(value, dict) or not isinstance(other[section], dict):
                if other[section] != value:
                    outcome[section] = other[section]
                continue
            for key, item in value.items():
                if other[section][key] != item:
                    outcome[f"{section}.{key}"] = other[section][key]
        _add(outcomes, outcome)
    return outcomes


def valid_bin_values(trace: QualityTrace) -> list[tuple[list[float], list[float]]] | None:
    """For each subset of the tied bins left out, the brightness and the slope it can
    publish: each rounded, and also its other rounding where the unrounded value is
    within its bound (``proxy_tolerances``) of a half step."""
    assert trace.tied_spectrum is not None
    freqs, power, bin_error, valid, tied = trace.tied_spectrum
    if np.any(tied & ~valid):
        return None
    flippable = np.flatnonzero(tied)
    if len(flippable) > MAX_FLIPPED_BINS:
        return None

    def published(value: float, tolerance: float) -> list[float]:
        rounded = [round(value, 3)]
        if rounding_tie(value, tolerance, 3):
            rounded.append(other_rounding(value, 3))
        return rounded

    values = []
    for size in range(1, len(flippable) + 1):
        for subset in combinations(flippable, size):
            mask = valid.copy()
            mask[list(subset)] = False
            brightness, slope = proxies_from_bins(freqs, power, mask)
            # Fewer than two bins left is an availability tie, which the trace marks
            # and which has no computed outcomes.
            if brightness is not None and slope is not None:
                brightness_tolerance, slope_tolerance = proxy_tolerances(
                    freqs, power, bin_error, mask
                )
                values.append(
                    (published(brightness, brightness_tolerance), published(slope, slope_tolerance))
                )
    return values


def quality_alternatives(kind: str, trace: QualityTrace) -> Alternatives | None:
    """The quality outcomes of one tie of one ``estimate_live_quality`` call."""
    if kind in ROUNDING_FIELDS:
        name, attribute = ROUNDING_FIELDS[kind]
        return [{name: other_rounding(getattr(trace, attribute), 3)}]
    if kind != "quality valid bins":
        return None
    values = valid_bin_values(trace)
    if values is None:
        return None
    result = trace.result
    outcomes: Alternatives = []
    for brightnesses, slopes in values:
        for brightness in brightnesses:
            for slope in slopes:
                outcome: Outcome = {}
                if brightness != result.brightness:
                    outcome["quality.brightness"] = brightness
                if slope != result.spectral_slope_db_per_octave:
                    outcome["quality.spectral_slope_db_per_octave"] = slope
                _add(outcomes, outcome)
    return outcomes


@dataclass
class SibilantLog:
    """Every ``add_samples`` call of one stream's sibilant accumulator, in order."""

    kwargs: dict[str, Any] = field(default_factory=dict)
    calls: list[tuple[np.ndarray, float, bool]] = field(default_factory=list)


def logging_sibilant_accumulator(
    log: SibilantLog,
) -> type[sibilants.StreamingSibilantAccumulator]:
    class LoggingAccumulator(sibilants.StreamingSibilantAccumulator):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)
            log.kwargs = kwargs

        def add_samples(
            self, frame: np.ndarray, *, start_time_s: float, is_voiced: bool = False
        ) -> Any:
            log.calls.append((np.array(frame, copy=True), start_time_s, is_voiced))
            return super().add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)

    return LoggingAccumulator


class _ForcedPops(sibilants.StreamingSibilantAccumulator):
    """The reference accumulator, popping ``pops`` peak entries at call ``at``."""

    def __init__(self, *, at: int, pops: int, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self._at, self._pops, self._call = at, pops, -1

    def add_samples(
        self, frame: np.ndarray, *, start_time_s: float, is_voiced: bool = False
    ) -> Any:
        self._call += 1
        return super().add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)

    def _track_high_power(self, end_time_s: float, high_power: float) -> None:
        if self._call != self._at:
            super()._track_high_power(end_time_s, high_power)
            return
        cutoff_s = end_time_s - self.window_duration_s
        while self._peak_high_powers and self._peak_high_powers[0][0] < cutoff_s:
            self._peak_high_powers.popleft()
        for _ in range(self._pops):
            self._peak_high_powers.pop()
        self._peak_high_powers.append((end_time_s, high_power))


def _pop_counts(
    queue: list[tuple[float, float]], high: float, tolerance: float, bounds: dict[float, float]
) -> tuple[int, set[int]]:
    """The reference's pop count, and every count the tied ``<=`` comparisons allow."""

    def tied(entry: tuple[float, float]) -> bool:
        return abs(entry[1] - high) <= bounds[entry[0]] + tolerance

    reference = 0
    while reference < len(queue) and queue[-1 - reference][1] <= high:
        reference += 1
    allowed = set()
    for count in range(len(queue) + 1):
        popped = queue[len(queue) - count :]
        if not all(entry[1] <= high or tied(entry) for entry in popped):
            continue
        if count == len(queue) or not queue[-1 - count][1] <= high or tied(queue[-1 - count]):
            allowed.add(count)
    assert reference in allowed
    return reference, allowed


def peak_tie_estimates(
    log: SibilantLog, index: int, through: int
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The estimate after call ``through``, as the reference gives it and for each other
    pop count the peak ties of call ``index`` allow."""
    rate = float(log.kwargs["sample_rate_hz"])
    accumulator = sibilants.StreamingSibilantAccumulator(**log.kwargs)
    bounds: dict[float, float] = {}
    for frame, start_time_s, is_voiced in log.calls[:index]:
        trace = trace_view(np.asarray(frame, dtype=np.float64), rate, start_time_s)
        if trace.view is not None:
            bounds[trace.view.end_time] = trace.high_tolerance
        accumulator.add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)
    frame, start_time_s, _ = log.calls[index]
    trace = trace_view(np.asarray(frame, dtype=np.float64), rate, start_time_s)
    view = trace.view
    assert view is not None
    cutoff = view.end_time - accumulator.window_duration_s
    queue = [entry for entry in accumulator._peak_high_powers if entry[0] >= cutoff]
    reference, allowed = _pop_counts(queue, view.high_power, trace.high_tolerance, bounds)
    estimates = {}
    for pops in sorted(allowed):
        forced = _ForcedPops(at=index, pops=pops, **log.kwargs)
        for frame, start_time_s, is_voiced in log.calls[: through + 1]:
            forced.add_samples(frame, start_time_s=start_time_s, is_voiced=is_voiced)
        estimates[pops] = forced.metrics().to_dict()
    return estimates.pop(reference), list(estimates.values())


def _forced_f0(samples: np.ndarray, kwargs: dict[str, Any], result: Any) -> Any:
    trace = trace_estimate_f0(samples, **kwargs)
    assert trace.f0 is not None and trace.result == result
    return replace(result, f0_hz=other_rounding(trace.f0, 2))


def _forced_confidence(samples: np.ndarray, kwargs: dict[str, Any], result: Any) -> Any:
    toward = -math.inf if result.confidence >= analyzer.PITCH_STANDALONE_CONFIDENCE else math.inf
    return replace(result, confidence=math.nextafter(analyzer.PITCH_STANDALONE_CONFIDENCE, toward))


# Per analyzer tie kind, how its ``estimate_f0`` call's result goes the other way.
FORCERS: dict[str, Callable[[np.ndarray, dict[str, Any], Any], Any]] = {
    "analyzer pitch: rounding": _forced_f0,
    "standalone confidence": _forced_confidence,
}


def forced_packet(
    chunks: Iterable[tuple[np.ndarray, float]],
    rate: int,
    config: RealtimeConfig,
    packet_index: int,
    call_index: int,
    kind: str,
) -> dict[str, Any]:
    """Packet ``packet_index`` of a rerun whose analyzer ``estimate_f0`` call
    ``call_index`` is forced the other way for ``kind``, with the latency clock fixed."""
    force = FORCERS[kind]
    calls = 0

    def estimate_f0(samples: np.ndarray, **kwargs: Any) -> Any:
        nonlocal calls
        result = pitch.estimate_f0(samples, **kwargs)
        if calls == call_index:
            result = force(samples, kwargs, result)
        calls += 1
        return result

    packets: list[dict[str, Any]] = []
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(analyzer.time, "perf_counter", lambda: 1.0)
        patch.setattr(analyzer, "estimate_f0", estimate_f0)
        live = analyzer.StreamingAnalyzer(config)
        for chunk, timestamp_s in chunks:
            accepted = live.accept_samples(chunk, sample_rate_hz=rate, timestamp_s=timestamp_s)
            packets.extend(packet.to_dict() for packet in accepted)
            if len(packets) > packet_index:
                return packets[packet_index]
    raise AssertionError(f"the rerun ended before packet {packet_index}")
