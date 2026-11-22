"""A parametric family of vocal-tract area functions.

A shape is a larynx tube, a back cavity, one constriction, a front cavity and a lip
section, with positions given as fractions of tract length so that one shape can be
rendered at any length. The named shapes are vowel-like members of the family, chosen
so that their resonances at 17.5 cm fall in the usual region of each vowel; they are
not measured area functions.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

import numpy as np

from benchmarks.tube.tract import Losses, Tract

REFERENCE_LENGTH_CM = 17.5
LARYNX_FRACTION = 2.0 / REFERENCE_LENGTH_CM
LARYNX_AREA_CM2 = 0.5
SECTIONS = 44


@dataclass(frozen=True)
class Shape:
    """Area-function parameters; areas in cm², positions as fractions of length."""

    back_area: float
    front_area: float
    constriction_position: float
    constriction_area: float
    constriction_width: float
    lip_area: float
    lip_fraction: float = 1.0 / REFERENCE_LENGTH_CM


SHAPES: dict[str, Shape] = {
    "schwa": Shape(3.0, 3.0, 0.60, 3.0, 0.10, 3.0),
    "i": Shape(8.0, 1.2, 0.76, 0.35, 0.13, 1.6),
    "e": Shape(5.0, 2.5, 0.72, 1.1, 0.13, 2.8),
    "a": Shape(1.1, 7.0, 0.30, 0.55, 0.14, 5.0),
    "o": Shape(2.2, 6.5, 0.38, 0.60, 0.13, 1.0, 1.5 / REFERENCE_LENGTH_CM),
    "u": Shape(6.0, 6.0, 0.60, 0.40, 0.10, 0.4, 1.8 / REFERENCE_LENGTH_CM),
}


def blend(first: Shape, second: Shape, weight: float) -> Shape:
    """Parameters ``weight`` of the way from ``first`` to ``second``."""
    return Shape(
        *(
            (1.0 - weight) * getattr(first, field.name) + weight * getattr(second, field.name)
            for field in fields(Shape)
        )
    )


def _smooth_step(position: np.ndarray, center: float, width: float) -> np.ndarray:
    """Raised-cosine step from 0 to 1 centered on ``center``."""
    ramp = np.clip((position - center) / width + 0.5, 0.0, 1.0)
    return 0.5 - 0.5 * np.cos(np.pi * ramp)


def area_function(shape: Shape, sections: int = SECTIONS) -> np.ndarray:
    """Section areas from glottis to lips."""
    position = (np.arange(sections) + 0.5) / sections
    body = shape.back_area + (shape.front_area - shape.back_area) * _smooth_step(
        position, shape.constriction_position, 2.0 * shape.constriction_width
    )
    dip = np.exp(-(((position - shape.constriction_position) / shape.constriction_width) ** 2))
    area = body - (body - shape.constriction_area) * dip
    from_larynx = _smooth_step(position, LARYNX_FRACTION, 0.06)
    area = LARYNX_AREA_CM2 + (area - LARYNX_AREA_CM2) * from_larynx
    to_lips = _smooth_step(position, 1.0 - shape.lip_fraction, 0.04)
    return np.asarray(area + (shape.lip_area - area) * to_lips, dtype=float)


def tract(
    shape: Shape,
    length_cm: float = REFERENCE_LENGTH_CM,
    *,
    sections: int = SECTIONS,
    losses: Losses | None = None,
    glottal_area_cm2: float = 0.0,
) -> Tract:
    """A tract of ``length_cm`` with equal-length sections."""
    areas = area_function(shape, sections)
    return Tract(
        tuple([length_cm / sections] * sections),
        tuple(float(area) for area in areas),
        Losses() if losses is None else losses,
        glottal_area_cm2=glottal_area_cm2,
    )
