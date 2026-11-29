"""Deterministic target-band-to-control sketches; no synthesis dependency."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import log, sqrt

# Hillenbrand et al. (1995), Table V, as used by klattwerk v0.2.1 (769371cf).
HILLENBRAND = {
    "masc": {
        "a": (768.0, 1333.0, 2522.0),
        "i": (342.0, 2322.0, 3000.0),
        "u": (378.0, 997.0, 2343.0),
    },
    "fem": {
        "a": (936.0, 1551.0, 2815.0),
        "i": (437.0, 2761.0, 3372.0),
        "u": (459.0, 1105.0, 2735.0),
    },
}


@dataclass(frozen=True)
class SketchParams:
    """Acoustic controls; vowel retains the target builder's vowel identity."""

    f0_hz: float
    formants_hz: tuple[float, ...]
    bandwidths_hz: tuple[float, ...]
    oq: float
    tilt_db: float
    ah_db: float
    duration_s: float
    vowel: str | None = None


class SketchUnavailable(ValueError):  # noqa: N818
    """The pitch or resonance target band is unavailable."""


def _tube(dispersion: float) -> tuple[float, ...]:
    return tuple((k + 0.5) * dispersion for k in range(5))


def _bandwidths(formants: tuple[float, ...]) -> tuple[float, ...]:
    """Fant-style affine losses; B1-B3 match klattwerk.vowel_bandwidths."""
    f1, f2, f3, f4, f5 = formants
    return (
        min(130.0, max(40.0, 30.0 + 0.08 * f1)),
        min(200.0, max(60.0, 40.0 + 0.04 * f2)),
        min(300.0, max(100.0, 60.0 + 0.04 * f3)),
        60.0 + 0.04 * f4,
        70.0 + 0.04 * f5,
    )


def sketch_from_targets(
    pitch_band: Mapping[str, float] | None,
    resonance_band: Mapping[str, float] | None,
    *,
    vowel: str | None,
    duration_s: float,
) -> SketchParams:
    """Use geometric pitch and arithmetic dispersion midpoints.

    Match tube_profile + vowel_track: blend Hillenbrand tables with the
    clamped log tract-scale ratio log(D/1000)/log(1.17), retaining tube F4/F5.
    """
    if pitch_band is None or resonance_band is None:
        raise SketchUnavailable("Pitch and resonance target bands are required")
    f0 = sqrt(pitch_band["low"] * pitch_band["high"])
    dispersion = (resonance_band["low"] + resonance_band["high"]) / 2
    formants = _tube(dispersion)
    if vowel is not None:
        blend = min(1.0, max(0.0, log(dispersion / 1000.0) / log(1.17)))
        formants = (
            tuple(
                (1 - blend) * m + blend * f
                for m, f in zip(HILLENBRAND["masc"][vowel], HILLENBRAND["fem"][vowel], strict=True)
            )
            + formants[3:]
        )
    return SketchParams(
        f0_hz=f0,
        formants_hz=formants,
        bandwidths_hz=_bandwidths(formants),
        oq=0.6,
        tilt_db=0.0,
        ah_db=0.0,
        duration_s=duration_s,
        vowel=vowel,
    )
