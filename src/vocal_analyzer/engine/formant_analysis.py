"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import parselmouth

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0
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
) -> PreparedFormantAnalysis:
    """Build one Burg formant analysis object using the selected ceiling.

    Raises ``parselmouth.PraatError`` (after logging the ceiling) if Burg
    analysis fails on the given audio.
    """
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
