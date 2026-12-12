"""Personal comparisons of dictionary vowels, kept apart from whole-take resonance."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import datetime
from statistics import fmean, median
from typing import Any, Literal

from vocal_analyzer.engine.method_versions import (
    ALIGNMENT_METHOD_VERSIONS,
    READING_VOWELS_METHOD_VERSION,
    method_version,
)
from vocal_analyzer.engine.pronunciation import base
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.timeline import AlignmentData

Formants = tuple[float, float, float]


@dataclass
class ReadingVowels:
    goal_profile: str
    vowels: dict[str, Formants]
    token_count: int  # noqa: V107
    passage_id: str | None
    max_formant_hz: float | None
    optimize_formant_ceiling: bool
    formant_mode: str
    method_versions: dict[str, str]


@dataclass
class VowelComparison:
    label: str
    baseline_hz: Formants  # noqa: V107
    current_hz: Formants  # noqa: V107
    variation_log: float  # noqa: V107
    shift_percent: float | None  # noqa: V107


@dataclass
class VowelBaseline:
    status: Literal[
        "unavailable",
        "set_goal",
        "outside_goal",
        "building",
        "baseline",
        "comparison",
        "no_match",
        "sparse",
        "incompatible",
    ]
    count: int
    matched: list[VowelComparison]
    mean_log_shift: float | None = None  # noqa: V107
    shift_percent: float | None = None  # noqa: V107


def _center(rows: list[Formants]) -> Formants:
    return median(r[0] for r in rows), median(r[1] for r in rows), median(r[2] for r in rows)


def reading_vowels(
    result: AnalysisResult, alignment: AlignmentData, settings: Mapping[str, Any]
) -> ReadingVowels:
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
    return ReadingVowels(
        goal_profile=settings["goal_profile"],
        vowels={key: _center(rows) for key, rows in groups.items()},
        token_count=sum(map(len, groups.values())),
        passage_id=settings.get("passage_id"),
        max_formant_hz=settings.get("max_formant_hz"),
        optimize_formant_ceiling=settings["optimize_formant_ceiling"],
        formant_mode=settings["formant_mode"],
        method_versions={
            "formants": method_version(
                result.analysis_method_version, "formants.per_vowel.vowel_segments.f1"
            ),
            "reading_vowels": READING_VOWELS_METHOD_VERSION,
            "ctc_wav2vec2": ALIGNMENT_METHOD_VERSIONS["ctc_wav2vec2"],
        },
    )


def _shift(current: Formants, base: Formants) -> float:
    return fmean(math.log(c / b) for c, b in zip(current, base, strict=True))


def _change(shift: float, variation: float) -> float | None:
    return 100 * math.expm1(shift) if abs(shift) > max(0.015, variation) + 1e-12 else None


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
    # A take can shift all its vowels together. Measure that spread over exactly
    # the same labels as the headline, keeping the three readings independent.
    spread = max(
        abs(fmean(_shift(ref[v.label], v.baseline_hz) for v in matched)) for ref in references
    )
    return VowelBaseline("comparison", 3, matched, mean, _change(mean, 3 * spread))


def _vowels(reading: dict[str, Any]) -> dict[str, Formants]:
    if not isinstance(reading.get("vowels"), dict):
        return {}
    return {
        key: (values[0], values[1], values[2])
        for key, values in reading["vowels"].items()
        if isinstance(key, str)
        and isinstance(values, list | tuple)
        and len(values) == 3
        and all(type(v) in (int, float) for v in values)
        and 0 < values[0] < values[1] < values[2] < math.inf
    }


def _eligible(reading: dict[str, Any], vowels: dict[str, Formants]) -> bool:
    count = reading.get("token_count")
    return len(vowels) >= 3 and type(count) is int and count >= max(5, len(vowels))


def _method(reading: dict[str, Any]) -> tuple[Any, ...] | None:
    versions = reading.get("method_versions")
    if (
        not isinstance(versions, dict)
        or not all(
            isinstance(versions.get(k), str) and versions[k]
            for k in ("formants", "reading_vowels", "ctc_wav2vec2")
        )
        or "max_formant_hz" not in reading
        or not isinstance(reading.get("optimize_formant_ceiling"), bool)
        or not isinstance(reading.get("formant_mode"), str)
    ):
        return None
    return (
        reading["max_formant_hz"],
        reading["optimize_formant_ceiling"],
        reading["formant_mode"],
        versions,
    )


def _order(timestamp: object, session_id: object) -> tuple[float, str] | None:
    if isinstance(timestamp, str) and isinstance(session_id, str):
        try:
            return datetime.fromisoformat(timestamp).timestamp(), session_id
        except (ValueError, OverflowError, OSError):
            pass
    return None


def present_vowel_baseline(
    reading: dict[str, Any],
    session_id: str,
    timestamp: str,
    history: list[dict[str, Any]],
    goal: str,
    goal_set_at: float | None,
) -> dict[str, Any]:
    """Select by recording time, independent of analysis completion and restore order."""
    now = _order(timestamp, session_id)
    if not now or not isinstance(reading, dict) or not isinstance(reading.get("goal_profile"), str):
        return asdict(VowelBaseline("unavailable", 0, []))
    current = _vowels(reading)
    if goal_set_at is None:
        return asdict(VowelBaseline("set_goal" if current else "unavailable", 0, []))
    if now[0] < goal_set_at or reading["goal_profile"] != goal:
        return asdict(VowelBaseline("outside_goal", 0, []))
    method = _method(reading)
    earlier = []
    incompatible = False
    for row in history:
        if not isinstance(row, dict) or not isinstance(other := row.get("reading"), dict):
            continue
        when = _order(row.get("timestamp"), row.get("id"))
        if (
            not when
            or when[0] < goal_set_at
            or when >= now
            or other.get("goal_profile") != goal
            or other.get("passage_id") != reading.get("passage_id")
        ):
            continue
        vowels = _vowels(other)
        if not _eligible(other, vowels):
            continue
        if method is None or _method(other) != method:
            incompatible = True
            continue
        earlier.append((when, vowels))
    count = min(len(earlier), 3)
    if not current:
        return asdict(VowelBaseline("unavailable", count, []))
    if method is None:
        return asdict(VowelBaseline("incompatible", 0, []))
    if count < 3:
        if not _eligible(reading, current):
            return asdict(VowelBaseline("sparse", count, []))
        if incompatible:
            return asdict(VowelBaseline("incompatible", count + 1, []))
        return asdict(VowelBaseline("building" if count < 2 else "baseline", count + 1, []))
    return asdict(_compare(current, [v for _, v in sorted(earlier, key=lambda item: item[0])[:3]]))
