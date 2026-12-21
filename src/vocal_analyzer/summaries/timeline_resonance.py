"""F1-F3 resonance of a saved take, read from its stored timeline formant tracks.

The row rule (``timeline_burg_f1_f3_v1``) gives each stored ``[t, f1, f2, f3]`` row the value
``(f3 - f1) / 2`` when all three formants are finite and ``0 < f1 < f2 < f3``, and no value
otherwise. The summary (``timeline_burg_f1_f3_median_v1``) is the median of the row values,
available when the usable rows cover at least 0.5 seconds. Both are computed
when a report is presented, so a report saved before they existed gains them on read.
docs/science/resonance-estimators.md states the contract.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal, TypeAlias

from vocal_analyzer.summaries.display_core import presentation

UnavailableReason: TypeAlias = Literal["no_tracks", "malformed_tracks", "short_support"]


@dataclass(frozen=True)
class F1F3Summary:
    """The median F1-F3 row value of a take, or the reason there is none."""

    estimator: str  # noqa: V107
    value_hz: float | None  # noqa: V107
    support_s: float  # noqa: V107
    """Usable rows times the frame step, in seconds to the millisecond."""
    unavailable_reason: UnavailableReason | None


@dataclass(frozen=True)
class F1F3Resonance:
    """The per-row F1-F3 series the timeline draws and the take's summary."""

    row_estimator: str  # noqa: V107
    series: list[tuple[float, float | None]]  # noqa: V107
    summary: F1F3Summary


def f1_f3_resonance(timeline: object) -> F1F3Resonance:
    """The F1-F3 series and summary of a stored report's timeline."""
    tracks = timeline.get("formant_tracks") if isinstance(timeline, dict) else None
    result = presentation("timeline", tracks=tracks)
    return F1F3Resonance(
        result["row_estimator"],
        [(time, value) for time, value in result["series"]],
        F1F3Summary(**result["summary"]),
    )


def present_f1_f3_resonance(report: dict[str, Any]) -> dict[str, Any]:
    """The ``resonance_f1_f3`` report field, computed from the report's stored timeline."""
    return {"resonance_f1_f3": asdict(f1_f3_resonance(report.get("timeline")))}
