"""Shared acoustic constants used across analysis and model validation."""

from typing import Final

# Approximate speed of sound in warm, humid air near vocal tract conditions.
# scripts/generate_acoustics_ts.py writes it into web/app/application/acoustics.generated.ts.
VTL_SPEED_OF_SOUND_CM_S = 35_000.0
MAX_CREDIBLE_VTL_CM = 25.0

# Above this median F0, raw H1-H2 stops carrying reliable gender-discrimination
# information (Iseli, Shue & Alwan 2007: above 175 Hz, H1*-H2* depends on F1
# and shows no significant sex difference) and the corrected pipeline is
# preferred. When no corrected metric is available, raw H1-H2 is suppressed.
HIGH_F0_SUPPRESSION_HZ: Final[float] = 175.0


def vtl_cm_from_dispersion(dispersion_hz: float) -> float:
    """Return the apparent tract length in cm implied by formant dispersion.

    VTL = c / (2 * dispersion), rounded to two decimals with Python's round.
    No credibility cap: the engine applies MAX_CREDIBLE_VTL_CM when it decides
    what to store. web/app/settings-logic.ts vtlCm restates this conversion, and
    tests/fixtures/web/vtl-parity.json holds the two to the same digits.
    """
    return round(VTL_SPEED_OF_SOUND_CM_S / (2.0 * dispersion_hz), 2)
