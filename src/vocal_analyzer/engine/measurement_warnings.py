"""Measurement warnings: the caveats an analysis attaches to its result as prose.

Each warning names a recording condition (low sample rate, high pitch, F0 close to
F1, low signal-to-noise ratio, clipping) that makes some measurements less
reliable. :mod:`vocal_analyzer.engine.metric_evidence` encodes the same conditions
as per-metric reason codes.
"""

from __future__ import annotations

from vocal_analyzer.engine.saved_stage2 import stage2
from vocal_analyzer.engine.voice_quality_correction import HarmonicSkipReason


def build_measurement_warnings(
    *,
    pitch_median_hz: float,
    f1_median_hz: float | None,
    has_voice_quality: bool,
    sample_rate_hz: int,
    estimated_snr_db: float | None = None,
    clipping_fraction: float = 0.0,
) -> list[str]:
    """Return scientific caution messages for unstable measurement conditions."""
    return list(
        stage2(
            "warnings",
            pitch_median_hz=pitch_median_hz,
            f1_median_hz=f1_median_hz,
            has_voice_quality=has_voice_quality,
            sample_rate_hz=sample_rate_hz,
            estimated_snr_db=estimated_snr_db,
            clipping_fraction=clipping_fraction,
        )
    )


def extraction_failure_warnings(
    *,
    has_voice_quality: bool,
    sample_rate_hz: int,
    voice_quality_skip_reason: HarmonicSkipReason | None,
    intensity_measured: bool,
) -> list[str]:
    """Return the warnings for harmonic voice-quality and intensity measures that are missing.

    Below 16 kHz :func:`build_measurement_warnings` already says why voice quality
    was not measured, so no harmonic warning is added there.
    """
    return list(
        stage2(
            "failures",
            has_voice_quality=has_voice_quality,
            sample_rate_hz=sample_rate_hz,
            voice_quality_skip_reason=voice_quality_skip_reason,
            intensity_measured=intensity_measured,
        )
    )
