"""Formant-corrected harmonic differences and preferred-metric selection.

Correction primitives are resolved lazily from voice_quality to avoid a circular
import and keep the established test patch points. Residual H1* is retired:
there are no validated population coefficients, and a within-recording refit
cannot preserve the source-level information the original measure requires.

The Iseli resonator gain depends on the sample rate it is evaluated at, so the
correction always uses ``PREPROCESS_TARGET_HZ``. At a recording's own rate,
typical formants and bandwidths move the H1*-A3 correction by 1.7-2.5 dB
between 16 and 44.1 kHz, well past the 1.0 dB benchmark tolerance.
"""

from __future__ import annotations

import logging
from math import isfinite
from typing import Literal

import numpy as np
import parselmouth

from vocal_analyzer.engine.audio import PREPROCESS_TARGET_HZ
from vocal_analyzer.models.results import PreferredMetricName, VoiceQualityResult

logger = logging.getLogger(__name__)

HarmonicSkipReason = Literal["harmonics_invalid_pitch", "harmonics_above_nyquist"]


def _extract_raw_h1_h2(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    second_harmonic_hz: float,
) -> tuple[parselmouth.Spectrum, float, float | None, float | None, float | None]:
    """Measure raw H1, H2 and their difference from the whole-recording spectrum.

    Returns ``(spectrum, search_radius_hz, raw_h1_db, raw_h2_db, raw_h1_h2_db)``.
    Propagates ``parselmouth.PraatError`` when the spectrum cannot be computed.
    """
    # Imported lazily; see module docstring.
    from vocal_analyzer.engine.voice_quality import (
        _MIN_SEARCH_RADIUS_HZ,
        _SEARCH_RADIUS_RATIO,
        _peak_amplitude_db,
    )

    spectrum = sound.to_spectrum()
    search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)
    raw_h1_amplitude_db = _peak_amplitude_db(
        spectrum,
        pitch_median_hz,
        search_radius_hz=search_radius_hz,
        harmonic_label="H1",
    )
    raw_h2_amplitude_db = _peak_amplitude_db(
        spectrum,
        second_harmonic_hz,
        search_radius_hz=search_radius_hz,
        harmonic_label="H2",
    )
    raw_h1_h2_db = (
        round(raw_h1_amplitude_db - raw_h2_amplitude_db, 2)
        if raw_h1_amplitude_db is not None and raw_h2_amplitude_db is not None
        else None
    )
    return spectrum, search_radius_hz, raw_h1_amplitude_db, raw_h2_amplitude_db, raw_h1_h2_db


def _compute_h1_a3(
    spectrum: parselmouth.Spectrum,
    *,
    corrected_h1_amplitude_db: float | None,
    formant_medians: tuple[float | None, float | None, float | None],
    bandwidth_medians: tuple[float | None, float | None, float | None],
    pitch_median_hz: float,
    nyquist_hz: float,
    search_radius_hz: float,
) -> float | None:
    """Return corrected H1-A3 (dB), or None when A3 is out of band or unmeasurable."""
    # Imported lazily; see module docstring.
    from vocal_analyzer.engine.voice_quality import _correct_harmonic_amplitude, _peak_amplitude_db

    f1_median, f2_median, f3_median = formant_medians
    b1_median, b2_median, b3_median = bandwidth_medians
    h1_a3_db = None
    if corrected_h1_amplitude_db is not None and f3_median is not None:
        a3_harmonic_number = max(1, round(f3_median / pitch_median_hz))
        a3_harmonic_hz = a3_harmonic_number * pitch_median_hz
        if a3_harmonic_hz < nyquist_hz:
            a3_raw_amplitude_db = _peak_amplitude_db(
                spectrum,
                a3_harmonic_hz,
                search_radius_hz=search_radius_hz,
                harmonic_label=f"H{a3_harmonic_number}/A3",
            )
            corrected_a3_amplitude_db = _correct_harmonic_amplitude(
                a3_raw_amplitude_db,
                a3_harmonic_hz,
                [
                    (f1_median, b1_median),
                    (f2_median, b2_median),
                    (f3_median, b3_median),
                ],
                sample_rate_hz=PREPROCESS_TARGET_HZ,
            )
            if corrected_a3_amplitude_db is not None:
                h1_a3_db = round(
                    corrected_h1_amplitude_db - corrected_a3_amplitude_db,
                    2,
                )
    return h1_a3_db


def _compute_corrected_h1_h2_and_h1_a3(
    spectrum: parselmouth.Spectrum,
    formant: parselmouth.Formant,
    voiced_times: np.ndarray,
    *,
    pitch_median_hz: float,
    second_harmonic_hz: float,
    nyquist_hz: float,
    search_radius_hz: float,
    raw_h1_amplitude_db: float | None,
    raw_h2_amplitude_db: float | None,
) -> tuple[float | None, float | None]:
    """Apply Iseli-Alwan formant correction to H1/H2 (and derive H1-A3).

    Returns ``(corrected_h1_h2_db, h1_a3_db)``. Propagates
    ``parselmouth.PraatError`` from the underlying Praat formant/spectrum calls.
    """
    # Imported lazily; see module docstring.
    from vocal_analyzer.engine.voice_quality import (
        _correct_harmonic_amplitude,
        _extract_median_bandwidths,
        _extract_median_formants,
    )

    f1_median, f2_median, f3_median = _extract_median_formants(formant, voiced_times)
    b1_median, b2_median, b3_median = _extract_median_bandwidths(formant, voiced_times)
    formant_pairs = [(f1_median, b1_median), (f2_median, b2_median)]

    corrected_h1_amplitude_db = _correct_harmonic_amplitude(
        raw_h1_amplitude_db,
        pitch_median_hz,
        formant_pairs,
        sample_rate_hz=PREPROCESS_TARGET_HZ,
    )
    corrected_h2_amplitude_db = _correct_harmonic_amplitude(
        raw_h2_amplitude_db,
        second_harmonic_hz,
        formant_pairs,
        sample_rate_hz=PREPROCESS_TARGET_HZ,
    )
    corrected_h1_h2_db = (
        round(corrected_h1_amplitude_db - corrected_h2_amplitude_db, 2)
        if corrected_h1_amplitude_db is not None and corrected_h2_amplitude_db is not None
        else None
    )

    h1_a3_db = _compute_h1_a3(
        spectrum,
        corrected_h1_amplitude_db=corrected_h1_amplitude_db,
        formant_medians=(f1_median, f2_median, f3_median),
        bandwidth_medians=(b1_median, b2_median, b3_median),
        pitch_median_hz=pitch_median_hz,
        nyquist_hz=nyquist_hz,
        search_radius_hz=search_radius_hz,
    )
    return corrected_h1_h2_db, h1_a3_db


def _raw_only_result(
    raw_h1_h2_db: float | None,
    *,
    pitch_median_hz: float,
    correction_failed: bool,
) -> VoiceQualityResult | None:
    """Build a raw-H1-H2-only result (or None) when correction is unavailable.

    Used both for the fast path (no formant / no voiced frames) and for the
    Praat-error fallback, which additionally flags ``correction_failed``.
    """
    # Imported lazily; see module docstring.
    from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ

    if raw_h1_h2_db is None:
        return None
    if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
        return VoiceQualityResult(
            raw_h1_h2_db=raw_h1_h2_db,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=correction_failed,
        )
    return VoiceQualityResult(
        raw_h1_h2_db=raw_h1_h2_db,
        preferred_metric="raw_h1_h2",
        correction_failed=correction_failed,
    )


def _assemble_corrected_result(
    *,
    raw_h1_h2_db: float | None,
    corrected_h1_h2_db: float | None,
    h1_a3_db: float | None,
    pitch_median_hz: float,
) -> VoiceQualityResult | None:
    """Pick the preferred metric and assemble the full VoiceQualityResult.

    Preference ladder: ``h1_a3`` -> ``corrected_h1_h2`` ->
    ``raw_h1_h2`` (the last only at or below the high-F0 suppression threshold).
    """
    # Imported lazily; see module docstring.
    from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ

    preferred_metric: PreferredMetricName | None = None
    if h1_a3_db is not None:
        preferred_metric = "h1_a3"
    elif corrected_h1_h2_db is not None:
        preferred_metric = "corrected_h1_h2"
    elif raw_h1_h2_db is not None and pitch_median_hz <= HIGH_F0_SUPPRESSION_HZ:
        preferred_metric = "raw_h1_h2"

    if preferred_metric is None and raw_h1_h2_db is None:
        return None
    return VoiceQualityResult(
        raw_h1_h2_db=raw_h1_h2_db,
        corrected_h1_h2_db=corrected_h1_h2_db,
        h1_a3_db=h1_a3_db,
        preferred_metric=preferred_metric,
        raw_h1_h2_suppressed_at_high_f0=(
            raw_h1_h2_db is not None
            and preferred_metric is None
            and pitch_median_hz > HIGH_F0_SUPPRESSION_HZ
        ),
    )


def harmonic_skip_reason(
    pitch_median_hz: float, sample_rate_hz: float
) -> HarmonicSkipReason | None:
    """Return why H1 and H2 cannot be measured at this median pitch, or None when they can.

    ``sample_rate_hz`` is the rate of the sound the spectrum is taken from,
    which after preprocessing can be lower than the file's own rate.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        return "harmonics_invalid_pitch"
    if pitch_median_hz * 2.0 >= sample_rate_hz / 2.0:
        return "harmonics_above_nyquist"
    return None


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: parselmouth.Formant | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    """Extract voice-quality measures (raw and, where possible, corrected) from one spectrum.

    Composes the per-stage helpers: raw H1-H2 extraction -> formant correction
    (H1-H2, H1-A3) -> preferred-metric assembly. A Praat failure
    at the correction stage falls back to a raw-H1-H2-only result flagged
    ``correction_failed``.
    """
    skip_reason = harmonic_skip_reason(pitch_median_hz, sound.sampling_frequency)
    if skip_reason is not None:
        logger.debug(
            "Voice quality unavailable (%s): median pitch %.3f Hz at %.0f Hz sample rate.",
            skip_reason,
            pitch_median_hz,
            sound.sampling_frequency,
        )
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    try:
        (
            spectrum,
            search_radius_hz,
            raw_h1_amplitude_db,
            raw_h2_amplitude_db,
            raw_h1_h2_db,
        ) = _extract_raw_h1_h2(
            sound,
            pitch_median_hz=pitch_median_hz,
            second_harmonic_hz=second_harmonic_hz,
        )
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality unavailable: spectrum computation failed.",
            exc_info=True,
        )
        return None

    if formant is None or len(voiced_times) == 0:
        return _raw_only_result(
            raw_h1_h2_db,
            pitch_median_hz=pitch_median_hz,
            correction_failed=False,
        )

    try:
        corrected_h1_h2_db, h1_a3_db = _compute_corrected_h1_h2_and_h1_a3(
            spectrum,
            formant,
            voiced_times,
            pitch_median_hz=pitch_median_hz,
            second_harmonic_hz=second_harmonic_hz,
            nyquist_hz=nyquist_hz,
            search_radius_hz=search_radius_hz,
            raw_h1_amplitude_db=raw_h1_amplitude_db,
            raw_h2_amplitude_db=raw_h2_amplitude_db,
        )
        return _assemble_corrected_result(
            raw_h1_h2_db=raw_h1_h2_db,
            corrected_h1_h2_db=corrected_h1_h2_db,
            h1_a3_db=h1_a3_db,
            pitch_median_hz=pitch_median_hz,
        )
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality: correction failed; returning raw H1-H2 only.",
            exc_info=True,
        )
        return _raw_only_result(
            raw_h1_h2_db,
            pitch_median_hz=pitch_median_hz,
            correction_failed=True,
        )
