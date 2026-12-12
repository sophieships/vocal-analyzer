"""Personal comparisons of dictionary vowels, kept apart from whole-take resonance."""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from statistics import fmean, median
from typing import Any, Literal

from vocal_analyzer.engine.pronunciation import base
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.timeline import AlignmentData

Formants = tuple[float, float, float]


@dataclass
class ReadingVowels:
    goal_profile: str
    vowels: dict[str, Formants]


@dataclass
class VowelComparison:
    label: str
    baseline_hz: Formants  # noqa: V107
    current_hz: Formants  # noqa: V107
    variation_log: float
    shift_percent: float | None  # noqa: V107


@dataclass
class VowelBaseline:
    status: Literal[
        "unavailable", "set_goal", "outside_goal", "building", "baseline", "comparison", "no_match"
    ]
    count: int
    matched: list[VowelComparison]
    mean_log_shift: float | None = None  # noqa: V107
    shift_percent: float | None = None  # noqa: V107


def _center(rows: list[Formants]) -> Formants:
    return median(r[0] for r in rows), median(r[1] for r in rows), median(r[2] for r in rows)


def reading_vowels(result: AnalysisResult, alignment: AlignmentData, goal: str) -> ReadingVowels:
    """One median triple per stressed or unstressed ARPAbet label per take."""
    labels = {
        (round(v.start, 4), round(v.end, 4)): f"{base(v.label)}{v.stress}"
        for v in alignment.vowel_segments
        if v.stress in (0, 1, 2)
    }
    groups: dict[str, list[Formants]] = defaultdict(list)
    if alignment.backend_name == "ctc_wav2vec2" and alignment.phone_segments:
        for segment in result.formants.vowel_segments:
            label = labels.get((segment.start_time, segment.end_time))
            if label and segment.f3 and 0 < segment.f1 < segment.f2 < segment.f3:
                groups[label].append((segment.f1, segment.f2, segment.f3))
    return ReadingVowels(goal, {key: _center(rows) for key, rows in groups.items()})


def _shift(current: Formants, base: Formants) -> float:
    return fmean(math.log(c / b) for c, b in zip(current, base, strict=True))


def _change(shift: float, variation: float) -> float | None:
    return 100 * math.expm1(shift) if abs(shift) > variation + 1e-12 else None


def _compare(current: dict[str, Formants], references: list[dict[str, Formants]]) -> VowelBaseline:
    matched = []
    shifts = []
    for label, triple in sorted(current.items()):
        if not all(label in row for row in references):
            continue
        rows = [row[label] for row in references]
        base = _center(rows)
        variation = max(abs(_shift(row, base)) for row in rows)
        shift = _shift(triple, base)
        shifts.append(shift)
        matched.append(VowelComparison(label, base, triple, variation, _change(shift, variation)))
    if not matched:
        return VowelBaseline("no_match", 3, [])
    mean = fmean(shifts)
    return VowelBaseline(
        "comparison", 3, matched, mean, _change(mean, fmean(v.variation_log for v in matched))
    )


def _eligible(reading: dict[str, Any], goal: str) -> dict[str, Formants]:
    if reading.get("goal_profile") != goal or not isinstance(reading.get("vowels"), dict):
        return {}
    # A malformed restored triple cannot enter a logarithm or spoil other readings.
    return {
        key: (values[0], values[1], values[2])
        for key, values in reading["vowels"].items()
        if isinstance(values, list | tuple)
        and len(values) == 3
        and all(isinstance(v, int | float) for v in values)
        and 0 < values[0] < values[1] < values[2] < math.inf
    }


def present_vowel_baseline(
    reading: dict[str, Any],
    session_id: str,
    timestamp: str,
    history: list[dict[str, Any]],
    goal: str,
    goal_set_at: float | None,
) -> dict[str, Any]:
    """Select by recording time, independent of analysis completion and restore order."""
    if goal_set_at is None:
        return asdict(VowelBaseline("set_goal" if reading["vowels"] else "unavailable", 0, []))
    now = (datetime.fromisoformat(timestamp).timestamp(), session_id)
    if now[0] < goal_set_at or reading["goal_profile"] != goal:
        return asdict(VowelBaseline("outside_goal", 0, []))
    earlier = []
    for row in history:
        try:
            when = (datetime.fromisoformat(row["timestamp"]).timestamp(), row["id"])
        except (ValueError, TypeError):
            continue
        if goal_set_at <= when[0] and when < now and (vowels := _eligible(row["reading"], goal)):
            earlier.append((when, vowels))
    current = _eligible(reading, goal)
    if not current:
        return asdict(VowelBaseline("unavailable", min(len(earlier), 3), []))
    if len(earlier) < 3:
        return asdict(
            VowelBaseline("building" if len(earlier) < 2 else "baseline", len(earlier) + 1, [])
        )
    return asdict(_compare(current, [v for _, v in sorted(earlier)[:3]]))
