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

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedFormantAnalysis:
    """An already-computed Burg formant analysis bundled with the ceiling used to produce it."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float

    def __post_init__(self) -> None:
        if self.formant_ceiling_hz <= 0:
            raise ValueError(
                f"formant_ceiling_hz must be positive, got {self.formant_ceiling_hz}"
            )


def _score_formant_track(
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> float:
    """Score a formant analysis by frame-to-frame smoothness of F1-F3.

    Lower scores indicate smoother (more physically plausible) formant tracks.
    Each NaN/missing value adds a fixed penalty.
    """
    nan_penalty = 1e6
    total_cost = 0.0

    for formant_index in (1, 2, 3):
        values = np.array([
            formant.get_value_at_time(formant_index, t)
            for t in voiced_times
        ])
        nan_mask = np.isnan(values)
        total_cost += float(np.sum(nan_mask)) * nan_penalty
        valid = values[~nan_mask]
        if len(valid) > 1:
            diffs = np.diff(valid)
            total_cost += float(np.sum(diffs ** 2))

    return total_cost


def select_formant_ceiling_corridor(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
) -> float:
    """Pick the Burg ceiling that produces the smoothest formant tracks.

    Evaluates each candidate in CORRIDOR_CEILINGS_HZ and returns the ceiling
    with the lowest smoothness score (Escudero et al. corridor method).
    """
    best_ceiling = float(HIGH_FORMANT_CEILING_HZ)
    best_score = float("inf")

    for ceiling in CORRIDOR_CEILINGS_HZ:
        try:
            formant = sound.to_formant_burg(
                maximum_formant=float(ceiling),
                max_number_of_formants=5,
            )
        except parselmouth.PraatError:
            continue

        score = _score_formant_track(formant, voiced_times)
        if score < best_score:
            best_score = score
            best_ceiling = float(ceiling)

    return best_ceiling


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
    is provided, selects the ceiling via corridor optimization (Escudero et al.)
    rather than the 3-tier pitch-based heuristic. Falls back to the 3-tier
    heuristic when corridor search is not possible.

    Raises ``parselmouth.PraatError`` (after logging the ceiling) if Burg
    analysis fails on the given audio.
    """
    if (
        optimize_ceiling
        and max_formant is None
        and voiced_times is not None
        and len(voiced_times) > 0
    ):
        formant_ceiling_hz = select_formant_ceiling_corridor(sound, voiced_times)
    else:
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
