"""Score each reading by how much of a tract change it shows and what else moves it.

A reading's slope is its change in 100 x natural log (decibels for treble balance) per
percent of tract length, fitted over the four length steps of one voice. Any other change is then
stated as the length change that would have moved the reading as far, so readings in
hertz, ratios and decibels share one unit.

The limits below were fixed before the first full run. One rule changed after it: a voice for
which a reading is withheld no longer counts against that reading at that pitch, because
showing nothing is not an error.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from benchmarks.resonance_truth.changes import (
    BASE,
    CHANGES,
    LENGTHS,
    PITCHES,
    SHORT_LENGTH,
    Change,
)
from benchmarks.resonance_truth.readings import READINGS

SLOPE_LIMITS = (0.7, 1.3)
FOOLED_PERCENT = 5.0
"""Half of the 10% length step, or about 0.9 cm of a 17.5 cm tract."""
FOOLED_WORST_PERCENT = 10.0
PITCH_SLOPE_LIMITS = (0.5, 1.5)
PITCH_MIN_VOICES = 4
"""Voices that must show a number at a pitch; all but one of those must be within limits."""
PITCH_REFERENCE = "150 Hz"
MIN_SLOPE = 0.25
"""Below this share of its own unit a reading has no length response to compare against."""

Rows = Mapping[tuple[str, str], Mapping[str, Any]]


def level(reading: str, value: float | None) -> float | None:
    """A reading on its scoring scale."""
    if value is None or not math.isfinite(value):
        return None
    return value if reading == "treble" else 100.0 * math.log(value)


def difference(rows: Rows, voice: str, reading: str, after: str, before: str) -> float | None:
    first = level(reading, rows[voice, before].get(reading))
    second = level(reading, rows[voice, after].get(reading))
    return None if first is None or second is None else second - first


def true_step(change: Change) -> float:
    """Length change in 100 x natural log; shorter is positive, as frequencies rise."""
    return -100.0 * math.log(change.length)


def length_slope(rows: Rows, voice: str, reading: str) -> dict[str, Any]:
    """Least-squares slope through the unchanged voice, and steps in the right direction."""
    steps = [
        (true_step(change), moved)
        for change in LENGTHS
        if (moved := difference(rows, voice, reading, change.name, BASE.name)) is not None
    ]
    if len(steps) < 2:
        return {"slope": None, "right": 0, "steps": len(steps)}
    true, moved = np.array(steps).T
    return {
        "slope": float(np.sum(true * moved) / np.sum(true**2)),
        "right": int(np.sum(true * moved > 0)),
        "steps": len(steps),
    }


def _median(values: Sequence[float]) -> float | None:
    return float(np.median(values)) if values else None


def summarize(rows: Rows, voices: Sequence[str]) -> dict[str, dict[str, Any]]:
    """Per reading: response to length, equivalents of every other change, and pitch range."""
    summary = {}
    for reading in READINGS:
        slopes = {voice: length_slope(rows, voice, reading) for voice in voices}
        known = [item["slope"] for item in slopes.values() if item["slope"] is not None]
        slope = _median(known)
        unit = 0.05 if reading == "treble" else MIN_SLOPE
        usable = slope is not None and slope > unit
        equivalents = {}
        for change in CHANGES:
            if change.group in ("base", "pitch_short"):
                continue
            before = PITCH_REFERENCE if change.group == "pitch" else BASE.name
            raw = {
                voice: moved
                for voice in voices
                if (moved := difference(rows, voice, reading, change.name, before)) is not None
            }
            scaled = (
                {voice: moved / slope for voice, moved in raw.items()} if slope and usable else {}
            )
            equivalents[change.name] = {
                "group": change.group,
                "raw_median": _median(list(raw.values())),
                "raw_all": list(raw.values()),
                "median": _median(list(scaled.values())),
                "worst": max(scaled.values(), key=abs) if scaled else None,
                "voices": len(raw),
                "by_voice": scaled,
            }
        summary[reading] = {
            "slope": slope,
            "slope_by_voice": slopes,
            "right": sum(item["right"] for item in slopes.values()),
            "steps": sum(item["steps"] for item in slopes.values()),
            "equivalents": equivalents,
            "pitch": {
                change.name: pitch_point(rows, voices, reading, change, slope) for change in PITCHES
            },
        }
    return summary


def pitch_point(
    rows: Rows, voices: Sequence[str], reading: str, change: Change, slope: float | None
) -> dict[str, Any]:
    """At one pitch: the share of a 10% shorter tract each voice shows, and the pitch bias."""
    step = -100.0 * math.log(SHORT_LENGTH)
    shares = {
        voice: moved / step
        for voice in voices
        if (moved := difference(rows, voice, reading, f"{change.name}, short", change.name))
        is not None
    }
    shifts = [
        moved
        for voice in voices
        if (moved := difference(rows, voice, reading, change.name, PITCH_REFERENCE)) is not None
    ]
    low, high = PITCH_SLOPE_LIMITS
    good = sum(low <= share <= high for share in shares.values())
    shift = _median(shifts)
    return {
        "share_by_voice": shares,
        "share_median": _median(list(shares.values())),
        "good": good,
        "voices": len(shares),
        "shift": shift,
        "usable": bool(
            len(shares) >= PITCH_MIN_VOICES
            and good >= len(shares) - 1
            and shift is not None
            and abs(shift) < FOOLED_PERCENT
        ),
    }


def fooled_by(item: Mapping[str, Any]) -> list[str]:
    """Unrelated changes that move a reading as much as a real 5% length change."""
    return [
        name
        for name, change in item["equivalents"].items()
        if change["group"] == "unrelated"
        and change["median"] is not None
        and (
            abs(change["median"]) >= FOOLED_PERCENT or abs(change["worst"]) >= FOOLED_WORST_PERCENT
        )
    ]


def separation(item: Mapping[str, Any]) -> float | None:
    """A 10% length step over a typical unrelated change: median absolute movements."""
    changes = item["equivalents"].values()
    real = [
        abs(item["equivalents"][change.name]["raw_median"])
        for change in LENGTHS
        if abs(change.length - 1.0) > 0.09
        and item["equivalents"][change.name]["raw_median"] is not None
    ]
    other = [
        value for change in changes if change["group"] == "unrelated" for value in change["raw_all"]
    ]
    middle = float(np.median(np.abs(other))) if other else 0.0
    return float(np.median(real)) / middle if real and middle > 0 else None


def responds(item: Mapping[str, Any]) -> bool:
    low, high = SLOPE_LIMITS
    return (
        item["slope"] is not None
        and low <= item["slope"] <= high
        and item["right"] == item["steps"]
    )
