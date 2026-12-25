"""The changes made to a voice, one at a time, and the anatomy each one has.

A change is relative to an unchanged copy of the same voice. Anatomical changes carry a
known answer: a tract length, or the resonances of a tube model whose lips, larynx or
tongue moved. Every other change leaves the tract alone, so a resonance reading should not
move at all.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cache

import numpy as np

from benchmarks.tube.shapes import REFERENCE_LENGTH_CM, SHAPES, Shape, area_function
from benchmarks.tube.tract import Tract, resonances

VOWELS = tuple(SHAPES)
FORMANT_COUNT = 5
LIP_SECTIONS = 3
LARYNX_SECTIONS = slice(5, 13)
"""Lower pharynx just above the larynx tube: about 3.2 cm at the reference length."""
TONGUE_SHIFT = 0.05
"""Constriction travel as a fraction of tract length: 0.9 cm at the reference length."""


@dataclass(frozen=True)
class Change:
    """One change; the defaults leave the voice as it was."""

    name: str
    group: str
    length: float = 1.0
    part: str = ""
    f0_hz: float | None = None
    source: str = ""
    after: str = ""
    content: str = ""
    rate: float = 1.0


BASE = Change("unchanged", "base")
SHORT_LENGTH = 0.9
PITCHES_HZ = (100.0, 150.0, 200.0, 250.0, 300.0, 400.0, 500.0)

LENGTHS = tuple(
    Change(
        f"tract {'shorter' if length < 1 else 'longer'} by {abs(length - 1):.0%}", "length", length
    )
    for length in (0.90, 0.95, 1.05, 1.10)
)
PARTS = (
    Change("lips spread", "part", part="lips_spread"),
    Change("lips rounded", "part", part="lips_rounded"),
    Change("larynx raised 1 cm", "part", part="larynx_raised"),
    Change("larynx lowered 1 cm", "part", part="larynx_lowered"),
    Change("tongue forward", "part", part="tongue_forward"),
    Change("tongue back", "part", part="tongue_back"),
)
UNRELATED = (
    Change("softer source (steeper tilt)", "unrelated", source="soft"),
    Change("pressed source (flatter tilt)", "unrelated", source="pressed"),
    Change("breathy", "unrelated", source="breathy"),
    Change("nasal", "unrelated", after="nasal"),
    Change("20 dB quieter", "unrelated", after="quiet"),
    Change("treble +10 dB", "unrelated", after="treble_up"),
    Change("treble -10 dB", "unrelated", after="treble_down"),
    Change("small microphone", "unrelated", after="small_mic"),
    Change("telephone band", "unrelated", after="phone"),
    Change("noise, 20 dB SNR", "unrelated", after="noise_20"),
    Change("noise, 10 dB SNR", "unrelated", after="noise_10"),
    Change("front vowels or first half", "unrelated", content="front"),
    Change("back vowels or second half", "unrelated", content="back"),
    Change("30% slower", "unrelated", rate=0.7),
    Change("40% faster", "unrelated", rate=1.4),
)
PITCHES = tuple(Change(f"{hz:g} Hz", "pitch", f0_hz=hz) for hz in PITCHES_HZ)
PITCHES_SHORT = tuple(
    replace(item, name=f"{item.name}, short", group="pitch_short", length=SHORT_LENGTH)
    for item in PITCHES
)
CHANGES = (BASE, *LENGTHS, *PARTS, *UNRELATED, *PITCHES, *PITCHES_SHORT)


def articulated(shape: Shape, length_cm: float, part: str = "") -> Tract:
    """The tube for one vowel with one articulator moved and the rest held still."""
    if part.startswith("tongue"):
        step = TONGUE_SHIFT if part == "tongue_forward" else -TONGUE_SHIFT
        shape = replace(shape, constriction_position=shape.constriction_position + step)
    areas = area_function(shape)
    lengths = np.full(len(areas), length_cm / len(areas))
    size = length_cm / REFERENCE_LENGTH_CM
    if part.startswith("lips"):
        area, growth_cm = (1.5, -0.4) if part == "lips_spread" else (0.4, 0.8)
        areas[-LIP_SECTIONS:] *= area
        lengths[-LIP_SECTIONS:] += growth_cm * size / LIP_SECTIONS
    elif part.startswith("larynx"):
        growth_cm = -1.0 if part == "larynx_raised" else 1.0
        lengths[LARYNX_SECTIONS] += growth_cm * size / len(lengths[LARYNX_SECTIONS])
    return Tract(tuple(map(float, lengths)), tuple(map(float, areas)))


@cache
def vowel_poles(length_cm: float, part: str) -> dict[str, np.ndarray]:
    """True F1 to F5 of every vowel, in Hz."""
    return {
        name: np.array(
            [
                pole.frequency_hz
                for pole in resonances(articulated(shape, length_cm, part), grid_step_hz=8.0)
            ][:FORMANT_COUNT]
        )
        for name, shape in SHAPES.items()
    }


def pole_ratios(change: Change, length_cm: float) -> dict[str, np.ndarray]:
    """Changed over unchanged resonances per vowel: what a moved articulator does."""
    base = vowel_poles(length_cm, "")
    moved = vowel_poles(length_cm, change.part)
    return {name: moved[name] / base[name] / change.length for name in base}


def dispersion_hz(formants: np.ndarray) -> float:
    """Slope of the formants against 1, 2, 3...: the app's spacing for F1 to F3 or F4."""
    return float(np.polyfit(np.arange(1, len(formants) + 1), formants, 1)[0])
