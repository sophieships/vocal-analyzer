"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass

import numpy as np
import parselmouth

from vocal_analyzer.engine import formant_scoring
from vocal_analyzer.engine.saved import BurgTrack, burg, measure

__all__ = [
    "CORRIDOR_CEILINGS_HZ",
    "CORRIDOR_COARSE_STRIDE",
    "PreparedFormantAnalysis",
    "is_formant_within_ceiling",
    "is_out_of_band_formant",
    "prepare_formant_analysis",
    "select_formant_ceiling",
]

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0

CORRIDOR_CEILINGS_HZ = (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)
# Coarse-to-fine stride over ``CORRIDOR_CEILINGS_HZ``: the coarse pass samples
# every ``CORRIDOR_COARSE_STRIDE``-th grid point (2 -> 4500/5000/5500/6000/6500,
# five Burg evaluations), then a refine pass evaluates the un-sampled 250 Hz
# neighbors bracketing the coarse winner. The winner is always one of the
# original nine grid ceilings.
CORRIDOR_COARSE_STRIDE = 2
logger = logging.getLogger(__name__)


def is_formant_within_ceiling(value: float, ceiling_hz: float) -> bool:
    """Return True if a Burg formant reading is a usable in-band frequency.

    Praat's Burg tracker resamples to twice the ceiling it is given and
    resolves formant candidates up to that ceiling, so a value above the
    ceiling is physically impossible; values at or below it are accepted (the
    inclusive boundary is deliberate). At least one Linux CI Praat build has
    emitted out-of-band frequencies — in one case a per-vowel median
    came back as 14050.9 Hz under a corridor ceiling of at most 6.5 kHz (root
    cause still unknown). Treat such readings like a NaN so
    spurious out-of-band samples cannot dominate a formant median.

    ``math.isfinite`` also rejects ``inf``/``-inf`` (stricter than a bare
    ``not isnan``), and a non-positive frequency is never a real formant.
    """
    return math.isfinite(value) and 0.0 < value <= ceiling_hz


def is_out_of_band_formant(value: float, ceiling_hz: float) -> bool:
    """True if a reading is a real frequency above the ceiling (impossible).

    Distinguishes the out-of-band case from an ordinary undefined (NaN)
    reading so callers can count and warn on only the anomalous drops — an
    undefined formant is routine, an above-ceiling one signals a defective
    engine build.
    """
    return math.isfinite(value) and value > ceiling_hz


@dataclass(frozen=True)
class PreparedFormantAnalysis:
    """An already-computed Burg formant analysis bundled with the ceiling used to produce it."""

    formant: BurgTrack
    formant_ceiling_hz: float
    # True only when the corridor ceiling search chose the ceiling; a fixed
    # ``max_formant`` or the pitch heuristic leaves it False.
    ceiling_search_ran: bool = False
    reduced_order_search_ran: bool = False
    # The four-formant refit at the same ceiling whose F4 replaces ``formant``'s F4;
    # None when the search adopted no refit.
    f4_formant: BurgTrack | None = None

    def __post_init__(self) -> None:
        if self.formant_ceiling_hz <= 0:
            raise ValueError(f"formant_ceiling_hz must be positive, got {self.formant_ceiling_hz}")

    @property
    def f4_refit_adopted(self) -> bool:
        return self.f4_formant is not None

    def formant_for(self, index: int) -> BurgTrack:
        """The Burg analysis that supplies formant *index*."""
        if index == 4 and self.f4_formant is not None:
            return self.f4_formant
        return self.formant


@dataclass(frozen=True)
class _CorridorSelection:
    """Winning result from corridor ceiling search.

    ``score`` is the winner's roughness cost (roughness plus NaN penalty),
    ``identity`` its identity-continuity cost and ``bandwidth`` its bandwidth
    cost; the search ranks plausible candidates by their sum. ``identity`` is
    0.0 when no consensus exists, and ``identity`` and ``bandwidth`` are 0.0
    when the winner came from the all-implausible fallback. ``plausible`` counts the
    candidates that passed the plausibility floor out of the ``evaluated``
    candidates that were scored without error.
    """

    formant: BurgTrack
    formant_ceiling_hz: float
    score: float
    identity: float = 0.0
    bandwidth: float = 0.0
    plausible: int = 0
    evaluated: int = 0
    reduced_order_search_ran: bool = False
    f4_formant: BurgTrack | None = None


def _select_formant_analysis_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int,
) -> _CorridorSelection | None:
    """Score one fit at a time. Only reconstruct the selected tracks."""
    scores: list[float] = []
    while len(decision := measure("corridor", scores, (), max_number_of_formants)) == 2:
        order, ceiling = map(int, decision)
        try:
            score = formant_scoring.score_ceiling(sound, order, ceiling, voiced_times)
        except (TypeError, ValueError, OverflowError):
            logger.warning(
                "Corridor candidate %.0f Hz failed during scoring.", ceiling, exc_info=True
            )
            score = np.full(10, np.nan)
        scores.extend((order, ceiling, *score))

    if not len(decision):
        logger.warning("Corridor ceiling search failed for all %d candidates.", len(scores) // 12)
        return None
    order, ceiling, roughness, identity, bandwidth, plausible_count, evaluated, retry, refit = (
        decision.tolist()
    )
    if plausible_count == 0:
        logger.warning(
            "Corridor ceiling search found no plausible candidate among %d; "
            "ranking by roughness alone.",
            evaluated,
        )
    logger.info(
        "Corridor ceiling search selected %.0f Hz "
        "(roughness %.3f, identity %.3f, bandwidth %.3f, plausible %d/%d).",
        ceiling,
        roughness,
        identity,
        bandwidth,
        plausible_count,
        evaluated,
    )

    def track(count: int) -> BurgTrack:
        return burg(sound, maximum_formant=ceiling, max_number_of_formants=count)

    return _CorridorSelection(
        track(int(order)),
        ceiling,
        roughness,
        identity,
        bandwidth,
        int(plausible_count),
        int(evaluated),
        bool(retry),
        track(4) if refit else None,
    )


def select_formant_ceiling(
    pitch_median_hz: float | None,
    *,
    max_formant: float | None = None,
) -> float:
    """Return the Burg ceiling for this sample.

    Manual overrides win. Otherwise, unknown pitch (`None` or non-positive)
    defaults to 5500 Hz. Known pitch uses these thresholds:
    `< 150.0` -> 5000 Hz, `150.0 <= x < 180.0` -> 5250 Hz, `>= 180.0` -> 5500 Hz.
    """
    if max_formant is not None:
        if max_formant <= 0:
            raise ValueError(f"max_formant must be positive, got {max_formant}")
        return float(max_formant)
    if pitch_median_hz is None or pitch_median_hz <= 0:
        return HIGH_FORMANT_CEILING_HZ
    if pitch_median_hz < 150.0:
        return LOW_FORMANT_CEILING_HZ
    # This analyzer heuristic tunes Burg ceilings; it is not the perceptual
    # pitch boundary used for masculine/androgynous/feminine range labels.
    if pitch_median_hz < 180.0:
        return MID_FORMANT_CEILING_HZ
    return HIGH_FORMANT_CEILING_HZ


def prepare_formant_analysis(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float | None = None,
    max_formant: float | None = None,
    max_number_of_formants: int = 5,
    optimize_ceiling: bool = True,
    voiced_times: np.ndarray | None = None,
) -> PreparedFormantAnalysis:
    """Build one Burg formant analysis object using the selected ceiling.

    When *optimize_ceiling* is True, *max_formant* is None, and *voiced_times*
    contains at least two voiced timestamps, selects the ceiling via corridor
    optimization (Escudero et al.) rather than the 3-tier pitch-based
    heuristic. Falls back to the heuristic when corridor optimization is
    disabled, unavailable, or all candidates fail.

    Raises ``ValueError`` (after logging the ceiling) if Burg
    analysis fails on the given audio.
    """
    corridor_reason: str | None = None
    if not optimize_ceiling:
        corridor_reason = "optimization disabled"
    elif max_formant is not None:
        corridor_reason = "explicit max_formant override"
    elif voiced_times is None:
        corridor_reason = "voiced_times unavailable"
    elif len(voiced_times) < 2:
        corridor_reason = "need at least 2 voiced time points"

    if corridor_reason is None:
        assert voiced_times is not None
        corridor_selection = _select_formant_analysis_corridor(
            sound,
            voiced_times,
            max_number_of_formants=max_number_of_formants,
        )
        if corridor_selection is not None:
            return PreparedFormantAnalysis(
                formant=corridor_selection.formant,
                formant_ceiling_hz=corridor_selection.formant_ceiling_hz,
                ceiling_search_ran=True,
                reduced_order_search_ran=corridor_selection.reduced_order_search_ran,
                f4_formant=corridor_selection.f4_formant,
            )
        logger.info("Falling back to heuristic formant ceiling after corridor failure.")
    elif optimize_ceiling:
        logger.info(
            "Skipping corridor ceiling optimization: %s; using heuristic ceiling.",
            corridor_reason,
        )

    formant_ceiling_hz = select_formant_ceiling(
        pitch_median_hz,
        max_formant=max_formant,
    )
    try:
        formant = burg(
            sound,
            maximum_formant=formant_ceiling_hz,
            max_number_of_formants=max_number_of_formants,
        )
    except ValueError:
        logger.warning(
            "Burg formant analysis failed at %.0f Hz ceiling.",
            formant_ceiling_hz,
            exc_info=True,
        )
        raise
    return PreparedFormantAnalysis(
        formant=formant,
        formant_ceiling_hz=formant_ceiling_hz,
    )
