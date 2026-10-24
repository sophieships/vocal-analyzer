"""Shared acoustic constants used across analysis and model validation."""

VTL_SPEED_OF_SOUND_CM_S = 35_000.0
# Approximate speed of sound in warm, humid air near vocal tract conditions.
MAX_CREDIBLE_VTL_CM = 25.0


def vtl_cm_from_dispersion(dispersion_hz: float) -> float:
    """Return the vocal-tract length in cm implied by a formant dispersion.

    VTL = c / (2 * dispersion), rounded to two decimals with Python's round.
    No credibility cap: the engine applies MAX_CREDIBLE_VTL_CM when it decides
    what to store. web/app/settings-logic.ts vtlCm restates this conversion, and
    tests/fixtures/web/vtl-parity.json holds the two to the same digits.
    """
    return round(VTL_SPEED_OF_SOUND_CM_S / (2.0 * dispersion_hz), 2)
