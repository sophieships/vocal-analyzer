"""Measurement warnings: the caveats an analysis attaches to its result as prose.

Each warning names a recording condition (low sample rate, high pitch, F0 close to
F1, low signal-to-noise ratio, clipping) that makes some measurements less
reliable. :mod:`vocal_analyzer.engine.metric_evidence` encodes the same conditions
as per-metric reason codes.
"""

from __future__ import annotations

from vocal_analyzer.engine.constants import (
    LOW_SAMPLE_RATE_SKIP_HZ,
    RECORDING_QUALITY_WARNING_OPENINGS,
)
from vocal_analyzer.engine.quality import CLIPPING_WARNING_FRACTION, SNR_WARNING_THRESHOLD_DB
from vocal_analyzer.engine.voice_quality_correction import HarmonicSkipReason
from vocal_analyzer.models.acoustics import HIGH_F0_SUPPRESSION_HZ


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
    opening = RECORDING_QUALITY_WARNING_OPENINGS
    warnings: list[str] = []
    low_sample_rate = sample_rate_hz < LOW_SAMPLE_RATE_SKIP_HZ
    if low_sample_rate:
        warnings.append(
            f"{opening['sample_rate_below_16khz']}, so resonance, voice quality H1* and "
            "sibilants were not measured: the recording lacks the high frequencies they need."
        )
    # The Burg and source-filter warnings only make sense when formants were
    # actually extracted; below 16 kHz the analyzer skips that pipeline so the
    # "treat resonance estimates cautiously" note would misleadingly imply
    # resonance estimates exist.
    if not low_sample_rate and pitch_median_hz > 200.0:
        warnings.append(
            f"{opening['high_f0_burg_instability']} (median pitch above 200 Hz), so read "
            "resonance numbers with caution."
        )
    if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ and has_voice_quality:
        warnings.append(
            f"Voice-quality measures above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz are less "
            "reliable for gender discrimination and should be treated descriptively."
        )
    if (
        not low_sample_rate
        and f1_median_hz is not None
        and f1_median_hz > 0
        and pitch_median_hz > (0.8 * f1_median_hz)
    ):
        warnings.append(
            "F0 is close to F1, which increases source-filter coupling and can bias formant "
            "and voice-quality measurements."
        )
    # SNR warning per Bridge2AI Voice Consortium (Awan et al. 2024). The
    # message ranks measurements by how much a noisy recording is likely
    # to bias each one — pitch most robust, whole-recording formants and
    # the resonance proxy cautionary, voice quality and HNR the most
    # biased. Per #74 this is informational only, never gates any metric.
    if estimated_snr_db is not None and estimated_snr_db < SNR_WARNING_THRESHOLD_DB:
        warnings.append(
            f"{opening['low_snr']} (signal-to-noise ratio about {estimated_snr_db:.0f} dB). "
            "Pitch is the most reliable number here. Read resonance with caution; "
            "voice-quality numbers, including HNR, are the most likely to be off."
        )
    if clipping_fraction >= CLIPPING_WARNING_FRACTION:
        warnings.append(
            f"{opening['clipping_detected']} ({clipping_fraction:.1%} of samples at the "
            "maximum level). Pitch may still be usable; read resonance and voice-quality "
            "numbers, including HNR, with caution."
        )
    return warnings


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
    warnings: list[str] = []
    if not has_voice_quality and sample_rate_hz >= LOW_SAMPLE_RATE_SKIP_HZ:
        if voice_quality_skip_reason == "harmonics_above_nyquist":
            warnings.append(
                "Harmonic voice-quality measures were not taken: twice the median pitch "
                "is above the highest frequency the analysis keeps."
            )
        elif voice_quality_skip_reason is None:
            warnings.append(
                "Harmonic voice-quality extraction was unsuccessful for this recording."
            )
    if not intensity_measured:
        warnings.append("Intensity measurement was unsuccessful for this recording.")
    return warnings
