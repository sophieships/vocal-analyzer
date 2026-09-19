"""Leaf constants shared between the engine and lightweight CLI renderers.

This module deliberately imports nothing beyond the stdlib so that a caller
that only needs a threshold constant (e.g. the CLI ``_voice_quality_render``
helper) does not transitively pull parselmouth, numpy, and the whole
engine/perception graph just to read an ``int``. The engine modules that own
the surrounding behaviour re-export these names, so existing importers keep
working.
"""

from __future__ import annotations

from typing import Final

# Below this sample rate the Nyquist is 8 kHz; Burg formant tracking and the
# H1-H2 / H1-A3 corrections are not physically meaningful, so the analyzer
# skips the resonance and voice-quality pipelines entirely. The CLI render
# helper imports this constant to keep its "skipped" placeholder copy in sync
# with what the analyzer actually did.
LOW_SAMPLE_RATE_SKIP_HZ: Final[int] = 16_000

# Above this median F0, raw H1-H2 stops carrying reliable gender-discrimination
# information (Simpson 2012 nasal/jitter limit) and the corrected pipeline is
# preferred. When no corrected metric is available, raw H1-H2 is suppressed.
HIGH_F0_SUPPRESSION_HZ: Final[float] = 175.0

PITCH_FLOOR_MIN: Final[float] = 40.0
PITCH_FLOOR_MAX: Final[float] = 600.0
PITCH_CEILING_MIN: Final[float] = 100.0
PITCH_CEILING_MAX: Final[float] = 1200.0
