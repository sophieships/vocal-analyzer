"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
import parselmouth

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0

CORRIDOR_CEILINGS_HZ = (4500, 4750, 5000, 5250, 5500, 5750, 6000, 6250, 6500)
FORMANT_TRACK_NAN_PENALTY = 1e6

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedFormantAnalysis:
    """An already-computed Burg formant analysis bundled with the ceiling used to produce it."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float

    def __post_init__(self) -> None:
        if self.formant_ceiling_hz <= 0:
            raise ValueError(f"formant_ceiling_hz must be positive, got {self.formant_ceiling_hz}")


@dataclass(frozen=True)
class _CorridorSelection:
    """Winning result from corridor ceiling search."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float
    score: float


def _score_formant_track(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> float:
    """Score a formant analysis by frame-to-frame F1-F3 roughness cost.

    Lower scores indicate smoother (more physically plausible) formant tracks.
    Each NaN/missing value adds a fixed penalty.
    """
    total_cost = 0.0

    for formant_index in (1, 2, 3):
        values = np.array([formant.get_value_at_time(formant_index, t) for t in voiced_times])
        nan_mask = np.isnan(values)
        total_cost += float(np.sum(nan_mask)) * FORMANT_TRACK_NAN_PENALTY
        valid = values[~nan_mask]
        if len(valid) > 1:
            diffs = np.diff(valid)
            total_cost += float(np.sum(diffs**2))

    return total_cost


def _select_formant_analysis_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int,
) -> _CorridorSelection | None:
    """Return the lowest-cost corridor candidate, reusing the winning Formant."""
    best_selection: _CorridorSelection | None = None

    for ceiling in CORRIDOR_CEILINGS_HZ:
        try:
            formant = sound.to_formant_burg(
                maximum_formant=float(ceiling),
                max_number_of_formants=max_number_of_formants,
            )
            score = _score_formant_track(formant, voiced_times)
        except parselmouth.PraatError:
            # A Praat failure in either ``to_formant_burg`` (analysis) or
            # ``get_value_at_time`` inside scoring: a per-candidate problem.
            # Skip this ceiling and try the next.
            logger.debug(
                "Corridor candidate %.0f Hz failed during Burg analysis.",
                float(ceiling),
                exc_info=True,
            )
            continue
        except (TypeError, ValueError, OverflowError):
            # The numeric/domain failure modes scoring can legitimately raise
            # (degenerate arrays, overflow). Matches the project's Praat numeric
            # extraction convention (see ``voice_quality.py`` CPPS handling).
            # Skip this candidate ceiling and try the next. Anything broader —
            # a bare ``RuntimeError`` (``PraatError`` is a ``RuntimeError``
            # subclass and is caught above), ``MemoryError``,
            # ``KeyboardInterrupt`` — is an unexpected failure and must
            # propagate rather than be swallowed as a benign "candidate
            # skipped".
            logger.warning(
                "Corridor candidate %.0f Hz failed during scoring.",
                float(ceiling),
                exc_info=True,
            )
            continue

        if best_selection is None or score < best_selection.score:
            best_selection = _CorridorSelection(
                formant=formant,
                formant_ceiling_hz=float(ceiling),
                score=score,
            )

    if best_selection is None:
        logger.warning(
            "Corridor ceiling search failed for all %d candidates.",
            len(CORRIDOR_CEILINGS_HZ),
        )
        return None

    logger.info(
        "Corridor ceiling search selected %.0f Hz (cost %.3f).",
        best_selection.formant_ceiling_hz,
        best_selection.score,
    )
    return best_selection


def select_formant_ceiling_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    *,
    max_number_of_formants: int = 5,
) -> float:
    """Pick the Burg ceiling that produces the smoothest formant tracks.

    Evaluates each candidate in CORRIDOR_CEILINGS_HZ and returns the ceiling
    with the lowest roughness cost (Escudero et al. corridor method).

    Raises ``parselmouth.PraatError`` if every candidate ceiling fails.
    """
    selection = _select_formant_analysis_corridor(
        sound,
        voiced_times,
        max_number_of_formants=max_number_of_formants,
    )
    if selection is None:
        raise parselmouth.PraatError("Corridor ceiling search failed for all candidates.")
    return selection.formant_ceiling_hz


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

    Raises ``parselmouth.PraatError`` (after logging the ceiling) if Burg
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
        formant = sound.to_formant_burg(
            maximum_formant=formant_ceiling_hz,
            max_number_of_formants=max_number_of_formants,
        )
    except parselmouth.PraatError:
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
