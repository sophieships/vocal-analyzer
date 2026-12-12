"""Saved voice quality, including smoothed cepstral peak prominence (CPPS)."""

import parselmouth

from vocal_analyzer.engine.saved import core, pcm
from vocal_analyzer.engine.voice_quality_correction import extract_corrected_voice_quality
from vocal_analyzer.engine.voice_quality_perturbation import (
    LtasMeasures,
    PerturbationMeasures,
    extract_ltas_measures,
    extract_perturbation_measures,
)

# ``__all__`` lists the locally defined ``extract_cpps`` and the names
# re-exported from the sibling modules, which marks those imports as
# intentional re-exports.
__all__ = [
    "LtasMeasures",
    "PerturbationMeasures",
    "extract_corrected_voice_quality",
    "extract_cpps",
    "extract_ltas_measures",
    "extract_perturbation_measures",
]


_CPPS_PITCH_FLOOR_HZ = 60.0
_CPPS_PITCH_CEILING_HZ = 330.0


def extract_cpps(sound: parselmouth.Sound) -> float | None:
    return core.extract_cpps(*pcm(sound))
