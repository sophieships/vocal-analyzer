"""Shared table layout: one section per displayed number."""

from __future__ import annotations

import math
from dataclasses import dataclass, field


@dataclass
class Row:
    """One recording measured several ways. ``truth`` is None for real recordings."""

    case: str
    truth: float | None
    app: float | None
    praat: float | None
    second: float | None


@dataclass
class Number:
    """One number the app shows, and what the comparison concluded about it."""

    key: str
    label: str
    unit: str
    definition: str  # What the app computes, in one or two sentences.
    praat_method: str  # The Praat command and settings, or "none".
    second_method: str  # The second library, or the published formula computed directly.
    ignorable: str  # The difference a user or listener would ignore, and why.
    verdict: str  # "agrees", "different definition", "setting" or "mistake".
    cause: str  # Why the tools differ, with the experiment that shows it.
    trust: str  # Which one to trust, decided by the known value.
    digits: int = 1
    rows: list[Row] = field(default_factory=list)


def _cell(value: float | None, digits: int) -> str:
    if value is None or not math.isfinite(value):
        return "none"
    return f"{value:.{digits}f}"


def section(number: Number) -> str:
    """Return the Markdown section for one number."""
    head = ["Recording", "Known", "App", "Praat", "Second tool"]
    table = ["| " + " | ".join(head) + " |", "| --- | ---: | ---: | ---: | ---: |"]
    for row in number.rows:
        known = "not known" if row.truth is None else _cell(row.truth, number.digits)
        cells = [_cell(v, number.digits) for v in (row.app, row.praat, row.second)]
        table.append("| " + " | ".join([row.case, known, *cells]) + " |")
    unit = f" ({number.unit})" if number.unit else ""
    facts = [
        f"- **Definition:** {number.definition}",
        f"- **Praat:** {number.praat_method}",
        f"- **Second tool:** {number.second_method}",
        f"- **Small enough to ignore:** {number.ignorable}",
        f"- **Result:** {number.verdict}",
        f"- **Cause of any gap:** {number.cause}",
        f"- **Trust:** {number.trust}",
    ]
    return "\n".join([f"### {number.label}{unit}", "", *facts, "", *table, ""])
