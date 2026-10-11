"""Leaf constants shared between the engine and lightweight CLI renderers.

This module deliberately imports nothing beyond the stdlib so that a caller
that only needs a threshold constant (e.g. the CLI ``_voice_quality_render``
helper) does not transitively pull parselmouth, numpy, and the whole
engine/perception graph just to read an ``int``. The engine modules that own
the surrounding behaviour re-export these names, so existing importers keep
working.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

# Below this sample rate the Nyquist is 8 kHz; Burg formant tracking and the
# H1-H2 / H1-A3 corrections are not physically meaningful, so the analyzer
# skips formants, the corrected H1-H2 / H1-A3 measures and sibilants. CPPS,
# LTAS, jitter and shimmer still run. The CLI render helper imports this
# constant to keep its "skipped" placeholder copy in sync with what the
# analyzer actually did.
LOW_SAMPLE_RATE_SKIP_HZ: Final[int] = 16_000

# Above this median F0, raw H1-H2 stops carrying reliable gender-discrimination
# information (Iseli, Shue & Alwan 2007: above 175 Hz, H1*-H2* depends on F1
# and shows no significant sex difference) and the corrected pipeline is
# preferred. When no corrected metric is available, raw H1-H2 is suppressed.
HIGH_F0_SUPPRESSION_HZ: Final[float] = 175.0

# Default F0 search bounds for a new analysis, and the range a caller may set.
DEFAULT_PITCH_FLOOR_HZ: Final[float] = 75.0
DEFAULT_PITCH_CEILING_HZ: Final[float] = 600.0
PITCH_FLOOR_MIN: Final[float] = 40.0
PITCH_FLOOR_MAX: Final[float] = 600.0
PITCH_CEILING_MIN: Final[float] = 100.0
PITCH_CEILING_MAX: Final[float] = 1200.0

# Opening words of each measurement warning that changes how a user should read
# the numbers, keyed by the metric-evidence reason code raised under the same
# condition. The analyzer starts each of these warnings with its opening words;
# the summaries registry uses them to tag stored warnings with the reason code,
# and Studio shows the tagged warnings as its recording-quality note.
RECORDING_QUALITY_WARNING_OPENINGS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "low_snr": "Recording appears noisy",
        "sample_rate_below_16khz": "Sample rate is below 16 kHz",
        "clipping_detected": "Recording appears clipped",
        "high_f0_burg_instability": "High pitch makes formant tracking less accurate",
    }
)


def validate_pitch_bounds(pitch_floor: float, pitch_ceiling: float) -> None:
    """Raise ``ValueError`` unless both bounds are in range and floor < ceiling."""
    for name, value, lower, upper in (
        ("pitch_floor", pitch_floor, PITCH_FLOOR_MIN, PITCH_FLOOR_MAX),
        ("pitch_ceiling", pitch_ceiling, PITCH_CEILING_MIN, PITCH_CEILING_MAX),
    ):
        if not math.isfinite(value) or not lower <= value <= upper:
            raise ValueError(f"{name} must be between {lower:g} and {upper:g} Hz")
    if pitch_floor >= pitch_ceiling:
        raise ValueError("pitch_ceiling must be greater than pitch_floor")
