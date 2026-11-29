"""F1-F3 resonance of a saved take, read from its stored timeline formant tracks.

The row rule (``timeline_burg_f1_f3_v1``) gives each stored ``[t, f1, f2, f3]`` row the value
``(f3 - f1) / 2`` when all three formants are finite and ``0 < f1 < f2 < f3``, and no value
otherwise. The summary (``timeline_burg_f1_f3_median_v1``) is the median of the row values,
available when the usable rows cover at least ``MIN_SUPPORT_S`` seconds. Both are computed
when a report is presented, so a report saved before they existed gains them on read.
docs/science/resonance-estimators.md states the contract.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass
from itertools import pairwise
from typing import Any, Literal, TypeAlias

ROW_ESTIMATOR = "timeline_burg_f1_f3_v1"
SUMMARY_ESTIMATOR = "timeline_burg_f1_f3_median_v1"
MIN_SUPPORT_S = 0.5

UnavailableReason: TypeAlias = Literal["no_tracks", "malformed_tracks", "short_support"]


@dataclass(frozen=True)
class F1F3Summary:
    """The median F1-F3 row value of a take, or the reason there is none."""

    estimator: str  # noqa: V107
    value_hz: float | None  # noqa: V107
    support_s: float
    """Usable rows times the frame step, in seconds to the millisecond."""
    unavailable_reason: UnavailableReason | None


@dataclass(frozen=True)
class F1F3Resonance:
    """The per-row F1-F3 series the timeline draws and the take's summary."""

    row_estimator: str  # noqa: V107
    series: list[tuple[float, float | None]]
    summary: F1F3Summary


def _number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _row_value(f1: float | None, f2: float | None, f3: float | None) -> float | None:
    if f1 is None or f2 is None or f3 is None:
        return None
    if not (math.isfinite(f1) and math.isfinite(f2) and math.isfinite(f3)):
        return None
    if not 0 < f1 < f2 < f3:
        return None
    return (f3 - f1) / 2


def _well_formed(tracks: list[Any]) -> bool:
    previous = -math.inf
    for row in tracks:
        if not isinstance(row, list | tuple) or len(row) != 4:
            return False
        time, *formants = row
        if not _number(time) or not math.isfinite(time) or time <= previous:
            return False
        if any(value is not None and not _number(value) for value in formants):
            return False
        previous = time
    return True


def _frame_step(times: list[float]) -> float | None:
    """The frame step of a stored time grid, or None with fewer than two times.

    Stored times are rounded to 0.1 ms, so consecutive differences on a 6.25 ms grid read
    6.2 or 6.3 ms. Each difference counts as the whole number of median differences it is
    closest to, and the step is the span divided by that count of frames.
    """
    if len(times) < 2:
        return None
    differences = [b - a for a, b in pairwise(times)]
    median_difference = statistics.median(differences)
    frames = sum(max(1, round(difference / median_difference)) for difference in differences)
    return (times[-1] - times[0]) / frames


def _unavailable(
    reason: UnavailableReason,
    series: list[tuple[float, float | None]],
    support_s: float = 0.0,
) -> F1F3Resonance:
    summary = F1F3Summary(SUMMARY_ESTIMATOR, None, support_s, reason)
    return F1F3Resonance(ROW_ESTIMATOR, series, summary)


def f1_f3_resonance(timeline: object) -> F1F3Resonance:
    """The F1-F3 series and summary of a stored ``report["timeline"]``."""
    tracks = timeline.get("formant_tracks") if isinstance(timeline, dict) else None
    if tracks is None or tracks == []:
        return _unavailable("no_tracks", [])
    if not isinstance(tracks, list) or not _well_formed(tracks):
        return _unavailable("malformed_tracks", [])
    series = [(row[0], _row_value(row[1], row[2], row[3])) for row in tracks]
    values = [value for _, value in series if value is not None]
    step = _frame_step([row[0] for row in tracks])
    # The recovered step can be off by the 0.1 ms time rounding spread over the span, so
    # support is stated to the millisecond.
    support_s = 0.0 if step is None else round(len(values) * step, 3)
    if support_s < MIN_SUPPORT_S:
        return _unavailable("short_support", series, support_s)
    summary = F1F3Summary(SUMMARY_ESTIMATOR, statistics.median(values), support_s, None)
    return F1F3Resonance(ROW_ESTIMATOR, series, summary)


def present_f1_f3_resonance(report: dict[str, Any]) -> dict[str, Any]:
    """The ``resonance_f1_f3`` report field, computed from the report's stored timeline."""
    return {"resonance_f1_f3": asdict(f1_f3_resonance(report.get("timeline")))}
