"""Deterministic measurement-to-control sketches; no synthesis dependency."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from math import log, sqrt

from vocal_analyzer.engine.formants import _compute_formant_dispersion_hz
from vocal_analyzer.models.results import AnalysisResult

# Hillenbrand et al. (1995), Table V, as used by klattwerk 54e62985.
HILLENBRAND = {
    "masc": {
        "a": (768.0, 1333.0, 2522.0), "i": (342.0, 2322.0, 3000.0),
        "u": (378.0, 997.0, 2343.0),
    },
    "fem": {
        "a": (936.0, 1551.0, 2815.0), "i": (437.0, 2761.0, 3372.0),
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
    provenance: tuple[str, ...]
    vowel: str | None = None


class SketchUnavailable(ValueError):  # noqa: N818
    """Required measurements or target bands are unavailable."""


def _oq(h1_h2: float) -> float:
    """Sketch by construction: clamp(0.6 + 0.02 H1-H2, 0.4, 0.8).

    Higher corrected H1-H2 gives larger OQ (Holmberg/Hanson direction).
    The coefficients are chosen controls, not an inverse measurement model.
    """
    return min(0.8, max(0.4, 0.6 + 0.02 * h1_h2))


def _tilt(slope: float) -> float:
    """Sketch by construction: clamp(-slope - 6, 0, 24) dB.

    A more negative LTAS slope gives greater source attenuation; -6 dB/oct
    is the chosen zero. Tract, F0 and OQ also affect measured spectral slope.
    """
    return min(24.0, max(0.0, -slope - 6.0))


def _tube(dispersion: float) -> tuple[float, ...]:
    return tuple((k + 0.5) * dispersion for k in range(5))


def _bandwidths(formants: tuple[float, ...]) -> tuple[float, ...]:
    """Fant-style affine losses; B1-B3 match klattwerk.vowel_bandwidths.

    B4 = 60 + .04 F4 and B5 = 70 + .04 F5 extend the upper-formant rule.
    """
    f1, f2, f3, f4, f5 = formants
    return (
        min(130.0, max(40.0, 30.0 + 0.08 * f1)),
        min(200.0, max(60.0, 40.0 + 0.04 * f2)),
        min(300.0, max(100.0, 60.0 + 0.04 * f3)),
        60.0 + 0.04 * f4, 70.0 + 0.04 * f5,
    )


def sketch_from_result(result: AnalysisResult, *, duration_s: float = 1.5) -> SketchParams:
    """Use whole-recording medians and sketch source controls from acoustic cues."""
    whole = result.formants.whole_recording
    if result.pitch.median <= 0 or whole is None:
        raise SketchUnavailable("Voiced pitch and whole-recording formants are required")
    f1, f2, f3 = whole.f1_median, whole.f2_median, whole.f3_median
    if min(f1, f2, f3) <= 0:
        raise SketchUnavailable("Whole-recording F1-F3 are required")
    dispersion = _compute_formant_dispersion_hz(f1=f1, f2=f2, f3=f3, f4=whole.f4_median)
    if dispersion is None:
        raise SketchUnavailable("Whole-recording formants must yield positive dispersion")
    frame = _tube(dispersion)
    notes = ["F1-F3: whole-recording medians", "F5: filled from fitted tube frame"]
    f4 = whole.f4_median
    if f4 is None:
        f4 = frame[3]
        notes.append("F4 absent: filled from tube frame")
    quality = result.voice_quality
    h1_h2 = quality.corrected_h1_h2_db if quality is not None else None
    slope = quality.spectral_slope_db_per_oct if quality is not None else None
    if h1_h2 is None:
        notes.append("OQ default 0.6: H1-H2 unavailable")
    if slope is None:
        notes.append("Tilt default 0 dB: spectral slope unavailable")
    perception = result.voice_quality_perception
    ah = 0.0
    if h1_h2 is not None and h1_h2 > 10 and perception is not None:
        ah = 0.47 * perception.breathiness
    elif perception is None:
        notes.append("Aspiration default 0 dB: breathiness unavailable")
    formants = (f1, f2, f3, f4, frame[4])
    return SketchParams(
        f0_hz=result.pitch.median, formants_hz=formants, bandwidths_hz=_bandwidths(formants),
        oq=0.6 if h1_h2 is None else _oq(h1_h2),
        tilt_db=0.0 if slope is None else _tilt(slope), ah_db=ah,
        duration_s=duration_s, provenance=tuple(notes),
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
        formants = tuple(
            (1 - blend) * m + blend * f
            for m, f in zip(HILLENBRAND["masc"][vowel], HILLENBRAND["fem"][vowel], strict=True)
        ) + formants[3:]
    return SketchParams(
        f0_hz=f0, formants_hz=formants, bandwidths_hz=_bandwidths(formants),
        oq=0.6, tilt_db=0.0, ah_db=0.0, duration_s=duration_s,
        provenance=("Target band midpoints; source defaults OQ 0.6, tilt/aspiration 0 dB",),
        vowel=vowel,
    )
