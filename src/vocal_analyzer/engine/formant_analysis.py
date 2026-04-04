"""Shared helpers for Burg formant extraction configuration."""

from __future__ import annotations

from dataclasses import dataclass

import parselmouth

LOW_FORMANT_CEILING_HZ = 5000.0
MID_FORMANT_CEILING_HZ = 5250.0
HIGH_FORMANT_CEILING_HZ = 5500.0


@dataclass(frozen=True)
class PreparedFormantAnalysis:
    """A configured Burg formant object plus the selected ceiling metadata."""

    formant: parselmouth.Formant
    formant_ceiling_hz: float
    max_number_of_formants: int


def select_formant_ceiling(
    pitch_median_hz: float | None,
    *,
    max_formant: float | None = None,
) -> float:
    """Return the Burg formant ceiling to use for this speaker/sample."""
    if max_formant is not None:
        return float(max_formant)
    if pitch_median_hz is None:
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
    """Build one Burg formant analysis object using the selected ceiling."""
    formant_ceiling_hz = select_formant_ceiling(
        pitch_median_hz,
        max_formant=max_formant,
    )
    return PreparedFormantAnalysis(
        formant=sound.to_formant_burg(
            maximum_formant=formant_ceiling_hz,
            max_number_of_formants=max_number_of_formants,
        ),
        formant_ceiling_hz=formant_ceiling_hz,
        max_number_of_formants=max_number_of_formants,
    )
