"""Voice-quality feature extraction helpers.

Current source-quality measures use harmonic-amplitude differences with optional
formant correction. They do not model nasal pole-zero effects, so Simpson
(2012) remains an important limitation when interpreting H1/H2-derived values.

CPPS (smoothed cepstral peak prominence) measures vocal periodicity/clarity
via the cepstral domain (Hillenbrand & Houde 1996; Heman-Ackah et al. 2003).
It is more robust to recording conditions than H1-H2-based measures (Bridge2AI
Voice Consortium, Awan et al. 2024).

LTAS and perturbation helpers were relocated to ``voice_quality_perturbation``;
they are descriptive timbre/cycle-to-cycle complements and do not participate
in the H1-H2 / CPPS preferred-metric ladder.
"""

from __future__ import annotations

import logging
from math import isfinite, log10, pi
from statistics import median
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

# The LTAS/perturbation descriptive measures were hoisted out to keep this
# module focused on the H1-H2/CPPS preferred-metric extraction pipeline (see
# the module docstring). This re-import is eager (this module is the
# higher-level side of the edge); ``voice_quality_perturbation``'s only
# reference back to ``voice_quality`` is a lazy, function-body-local import
# of ``_ltas_spectral_slope`` so the test suite's ``_MIN_SLOPE_BINS``
# monkeypatch on this module is still observed.
from vocal_analyzer.engine.voice_quality_perturbation import (
    LtasMeasures,
    PerturbationMeasures,
    extract_ltas_measures,
    extract_perturbation_measures,
)

# Per-frame H1*/residual helpers were relocated to ``voice_quality_spectra``;
# they are re-imported here so the public (and test-facing) surface of
# ``voice_quality`` is unchanged. ``voice_quality`` owns the low-level
# harmonic-correction/FFT-peak primitives that the per-frame H1* helper
# needs; only that helper reaches back, and it imports them lazily (see that
# module) to keep this dependency edge one-directional at import time.
# ``_ltas_spectral_slope`` stays in this module (below) because its
# ``_MIN_SLOPE_BINS`` floor is monkeypatched here by the test suite.
from vocal_analyzer.engine.voice_quality_spectra import (
    _compute_residual_h1_star,
    _extract_per_frame_h1_star_and_rms,
)
from vocal_analyzer.models.results import PreferredMetricName, VoiceQualityResult

# ``voice_quality_perturbation`` reaches back into this module for
# ``_ltas_spectral_slope`` (see the import comment above), so the LTAS/
# perturbation re-imports below must stay bound in *this* module's namespace
# even though nothing here calls them directly any more. ``__all__`` marks
# them as intentional re-exports so ruff doesn't flag them as unused.
__all__ = [
    "LtasMeasures",
    "PerturbationMeasures",
    "extract_ltas_measures",
    "extract_perturbation_measures",
]

_MIN_AMPLITUDE = 1e-12
_MIN_SEARCH_RADIUS_HZ = 20.0
_SEARCH_RADIUS_RATIO = 0.25
# Above this median F0, raw H1-H2 stops carrying reliable gender-discrimination
# information (Simpson 2012 nasal/jitter limit) and the corrected pipeline is
# preferred. When no corrected metric is available, raw H1-H2 is suppressed.
HIGH_F0_SUPPRESSION_HZ: Final[float] = 175.0
logger = logging.getLogger(__name__)


def _formant_correction_db(
    harmonic_freq: float,
    formant_freq: float | None,
    bandwidth: float | None,
) -> float:
    """Return the Iseli-Alwan correction for one harmonic/formant pairing."""
    if (
        formant_freq is None
        or bandwidth is None
        or not isfinite(formant_freq)
        or not isfinite(bandwidth)
        or bandwidth <= 0
    ):
        logger.debug(
            "Formant correction skipped: invalid inputs (formant_freq=%s, bandwidth=%s).",
            formant_freq,
            bandwidth,
        )
        return 0.0
    damping = bandwidth / (2.0 * pi)
    numerator = damping**2
    denominator = ((harmonic_freq - formant_freq) ** 2) + numerator
    if denominator <= 0:
        logger.debug(
            "Formant correction skipped: non-positive denominator "
            "(harmonic_freq=%s, formant_freq=%s).",
            harmonic_freq,
            formant_freq,
        )
        return 0.0
    return 10.0 * log10(1.0 + (numerator / denominator))


def _correct_harmonic_amplitude(
    raw_db: float | None,
    harmonic_freq: float,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
) -> float | None:
    """Subtract summed formant corrections from one measured harmonic amplitude.

    Returns None if *raw_db* is None or non-finite.
    """
    if raw_db is None or not isfinite(raw_db):
        return None
    correction_db = sum(
        _formant_correction_db(harmonic_freq, formant_freq, bandwidth)
        for formant_freq, bandwidth in formants_and_bandwidths
    )
    return round(raw_db - correction_db, 2)


def _extract_median_bandwidths(
    formant_obj: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> tuple[float | None, float | None, float | None]:
    """Return median B1/B2/B3 bandwidths over voiced frames."""

    def _median_bandwidth(formant_index: int) -> float | None:
        values = [
            bandwidth
            for time in voiced_times
            if isfinite(bandwidth := formant_obj.get_bandwidth_at_time(formant_index, float(time)))
            and bandwidth > 0
        ]
        if not values:
            return None
        return round(float(median(values)), 1)

    return (
        _median_bandwidth(1),
        _median_bandwidth(2),
        _median_bandwidth(3),
    )


def _extract_median_formants(
    formant_obj: parselmouth.Formant,
    voiced_times: np.ndarray,
) -> tuple[float | None, float | None, float | None]:
    """Return median F1/F2/F3 frequencies over voiced frames."""

    def _median_formant(formant_index: int) -> float | None:
        values = [
            frequency
            for time in voiced_times
            if isfinite(frequency := formant_obj.get_value_at_time(formant_index, float(time)))
            and frequency > 0
        ]
        if not values:
            return None
        return round(float(median(values)), 1)

    return (
        _median_formant(1),
        _median_formant(2),
        _median_formant(3),
    )


def _peak_amplitude_db(
    spectrum: parselmouth.Spectrum,
    target_frequency_hz: float,
    *,
    search_radius_hz: float,
    harmonic_label: str,
) -> float | None:
    """Return the strongest local bin amplitude near one harmonic in dB."""
    low_frequency_hz = max(
        spectrum.lowest_frequency,
        target_frequency_hz - search_radius_hz,
    )
    high_frequency_hz = min(
        spectrum.highest_frequency,
        target_frequency_hz + search_radius_hz,
    )
    if high_frequency_hz <= low_frequency_hz:
        logger.debug(
            "Spectral tilt unavailable: %s search window is empty around %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    low_bin = max(1, round(spectrum.get_bin_number_from_frequency(low_frequency_hz)))
    high_bin = min(
        spectrum.get_number_of_bins(),
        round(spectrum.get_bin_number_from_frequency(high_frequency_hz)),
    )
    if high_bin < low_bin:
        logger.debug(
            "Spectral tilt unavailable: %s bin window collapsed around %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    strongest_amplitude = 0.0
    for bin_number in range(low_bin, high_bin + 1):
        amplitude = abs(spectrum.get_value_in_bin(bin_number))
        if amplitude > strongest_amplitude:
            strongest_amplitude = amplitude

    if strongest_amplitude <= _MIN_AMPLITUDE:
        logger.debug(
            "Spectral tilt unavailable: no usable %s amplitude near %.1f Hz.",
            harmonic_label,
            target_frequency_hz,
        )
        return None

    return 20.0 * log10(strongest_amplitude)


def _peak_amplitude_db_from_fft(
    magnitudes: np.ndarray,
    freqs: np.ndarray,
    target_hz: float,
    search_radius_hz: float,
) -> float | None:
    """Return strongest amplitude near *target_hz* in dB from an FFT magnitude array.

    Numpy equivalent of ``_peak_amplitude_db`` that operates on pre-computed
    FFT outputs rather than a ``parselmouth.Spectrum``.
    """
    mask = (freqs >= target_hz - search_radius_hz) & (freqs <= target_hz + search_radius_hz)
    if not np.any(mask):
        return None
    peak = float(np.max(magnitudes[mask]))
    if peak <= _MIN_AMPLITUDE:
        return None
    return 20.0 * log10(peak)


# ── CPPS (smoothed cepstral peak prominence) ─────────────────────────
#
# Praat's "Get CPPS" parameters (Hillenbrand & Houde 1996, smoothed
# variant by Heman-Ackah et al. 2003; parameter standardization per the
# 2026 audit §3 citing Buckley, Abur & Stepp 2023):
#   pitch_floor/ceiling:        quefrency search band for the cepstral peak
#   time_averaging_window:      0.01 s  — audit recommendation (was 0.02)
#   quefrency_averaging_window: 0.001 s — audit recommendation (was 0.0005)
#   tolerance:                  0.05 (fraction around the peak)
#   trend_line:                 "Exponential decay" with "Robust slow" fit
#
# The audit warns that CPPS values range roughly 6-19 dB depending on
# these windows, so aligning with the literature-standard settings keeps
# our values comparable with published normative data. This change
# re-blesses all committed benchmark baselines — see the accompanying
# bench commit for baseline updates.
_CPPS_PITCH_FLOOR_HZ: Final[float] = 60.0
_CPPS_PITCH_CEILING_HZ: Final[float] = 330.0
_CPPS_TIME_AVERAGING_WINDOW: Final[float] = 0.01
_CPPS_QUEFRENCY_AVERAGING_WINDOW: Final[float] = 0.001
_CPPS_TOLERANCE: Final[float] = 0.05


def extract_cpps(
    sound: parselmouth.Sound,
) -> float | None:
    """Return smoothed cepstral peak prominence (CPPS) in dB.

    CPPS measures vocal periodicity — higher values indicate clearer,
    more periodic voicing.  Normative range for healthy voice is roughly
    13-18 dB (Hillenbrand & Houde 1996); breathy or dysphonic voices
    score lower.

    Returns ``None`` when the Praat cepstral pipeline fails (e.g. silent
    or very short audio).
    """
    try:
        cepstrogram = praat.call(
            sound,
            "To PowerCepstrogram",
            _CPPS_PITCH_FLOOR_HZ,
            0.002,
            5000.0,
            50,
        )
        cpps_db: float = praat.call(
            cepstrogram,
            "Get CPPS",
            True,  # subtract tilt before smoothing
            _CPPS_TIME_AVERAGING_WINDOW,
            _CPPS_QUEFRENCY_AVERAGING_WINDOW,
            _CPPS_PITCH_FLOOR_HZ,
            _CPPS_PITCH_CEILING_HZ,
            _CPPS_TOLERANCE,
            "Parabolic",
            0.001,  # trend line quefrency range floor (s)
            0.0,  # trend line quefrency range ceiling (0 = Nyquist)
            "Exponential decay",
            "Robust",
        )
    except (parselmouth.PraatError, TypeError, ValueError, OverflowError):
        logger.warning(
            "CPPS extraction failed.",
            exc_info=True,
        )
        return None

    if not isfinite(cpps_db):
        logger.debug("CPPS is non-finite (%.3f); returning None.", cpps_db)
        return None
    if cpps_db <= 0.0:
        logger.debug("CPPS is non-positive (%.3f); returning None.", cpps_db)
        return None
    return round(cpps_db, 2)


def extract_spectral_tilt(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
) -> float | None:
    """Estimate whole-recording H1-H2 spectral tilt in dB from one DFT spectrum.

    Returns ``None`` when the first two harmonics cannot be measured reliably or
    when a Praat/Parselmouth operation fails.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        logger.debug(
            "Spectral tilt unavailable: invalid median pitch %.3f Hz.",
            pitch_median_hz,
        )
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    if second_harmonic_hz >= nyquist_hz:
        logger.debug(
            "Spectral tilt unavailable: second harmonic %.1f Hz exceeds Nyquist %.1f Hz.",
            second_harmonic_hz,
            nyquist_hz,
        )
        return None

    try:
        spectrum = sound.to_spectrum()
        search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)
        h1_amplitude_db = _peak_amplitude_db(
            spectrum,
            pitch_median_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H1",
        )
        h2_amplitude_db = _peak_amplitude_db(
            spectrum,
            second_harmonic_hz,
            search_radius_hz=search_radius_hz,
            harmonic_label="H2",
        )
        if h1_amplitude_db is None or h2_amplitude_db is None:
            return None
        return round(h1_amplitude_db - h2_amplitude_db, 2)
    except parselmouth.PraatError:
        logger.warning(
            "Spectral tilt unavailable: failed while computing whole-recording H1-H2.",
            exc_info=True,
        )
        return None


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
) -> tuple[list[tuple[float | None, float | None]], float | None, float | None]:
    """Apply Iseli-Alwan formant correction to H1/H2 (and derive H1-A3).

    Returns ``(formant_pairs, corrected_h1_h2_db, h1_a3_db)`` where
    ``formant_pairs`` is the median F1/F2 (frequency, bandwidth) list that the
    residual-H1* stage reuses. Propagates ``parselmouth.PraatError`` from the
    underlying Praat formant/spectrum calls.
    """
    f1_median, f2_median, f3_median = _extract_median_formants(formant, voiced_times)
    b1_median, b2_median, b3_median = _extract_median_bandwidths(formant, voiced_times)
    formant_pairs = [(f1_median, b1_median), (f2_median, b2_median)]

    corrected_h1_amplitude_db = _correct_harmonic_amplitude(
        raw_h1_amplitude_db,
        pitch_median_hz,
        formant_pairs,
    )
    corrected_h2_amplitude_db = _correct_harmonic_amplitude(
        raw_h2_amplitude_db,
        second_harmonic_hz,
        formant_pairs,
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
    return formant_pairs, corrected_h1_h2_db, h1_a3_db


def _extract_residual_h1(
    sound: parselmouth.Sound,
    voiced_times: np.ndarray,
    formant_pairs: list[tuple[float | None, float | None]],
    *,
    pitch_median_hz: float,
) -> float | None:
    """Return the residual H1* speaker summary (Chai & Garellek 2022) or None."""
    h1_star_frames, rms_frames = _extract_per_frame_h1_star_and_rms(
        sound,
        pitch_median_hz,
        voiced_times,
        formant_pairs,
    )
    return _compute_residual_h1_star(h1_star_frames, rms_frames)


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
    residual_h1_db: float | None,
    pitch_median_hz: float,
) -> VoiceQualityResult | None:
    """Pick the preferred metric and assemble the full VoiceQualityResult.

    Preference ladder: ``residual_h1`` -> ``h1_a3`` -> ``corrected_h1_h2`` ->
    ``raw_h1_h2`` (the last only at or below the high-F0 suppression threshold).
    """
    preferred_metric: PreferredMetricName | None = None
    if residual_h1_db is not None:
        preferred_metric = "residual_h1"
    elif h1_a3_db is not None:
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
        residual_h1_db=residual_h1_db,
        preferred_metric=preferred_metric,
        raw_h1_h2_suppressed_at_high_f0=(
            raw_h1_h2_db is not None
            and preferred_metric is None
            and pitch_median_hz > HIGH_F0_SUPPRESSION_HZ
        ),
    )


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: parselmouth.Formant | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    """Extract voice-quality measures (raw and, where possible, corrected) from one spectrum.

    Composes the per-stage helpers: raw H1-H2 extraction -> formant correction
    (H1-H2, H1-A3) -> residual H1* -> preferred-metric assembly. A Praat failure
    at the correction stage falls back to a raw-H1-H2-only result flagged
    ``correction_failed``.
    """
    if not isfinite(pitch_median_hz) or pitch_median_hz <= 0:
        logger.debug(
            "Voice quality unavailable: invalid median pitch %.3f Hz.",
            pitch_median_hz,
        )
        return None

    second_harmonic_hz = pitch_median_hz * 2.0
    nyquist_hz = sound.sampling_frequency / 2.0
    if second_harmonic_hz >= nyquist_hz:
        logger.debug(
            "Voice quality unavailable: second harmonic %.1f Hz exceeds Nyquist %.1f Hz.",
            second_harmonic_hz,
            nyquist_hz,
        )
        return None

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
        formant_pairs, corrected_h1_h2_db, h1_a3_db = _compute_corrected_h1_h2_and_h1_a3(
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
        residual_h1_db = _extract_residual_h1(
            sound,
            voiced_times,
            formant_pairs,
            pitch_median_hz=pitch_median_hz,
        )
        return _assemble_corrected_result(
            raw_h1_h2_db=raw_h1_h2_db,
            corrected_h1_h2_db=corrected_h1_h2_db,
            h1_a3_db=h1_a3_db,
            residual_h1_db=residual_h1_db,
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


# ── LTAS spectral-slope helper ────────────────────────────────────────
#
# ``_ltas_spectral_slope`` is the one piece of the former LTAS section that
# stays in this module: the test suite monkeypatches its ``_MIN_SLOPE_BINS``
# floor directly on ``voice_quality`` (see the module docstring and the
# ``voice_quality_perturbation`` docstring), so the function must live where
# that attribute lookup resolves. ``extract_ltas_measures`` (now in
# ``voice_quality_perturbation``) calls it via a lazy import.
_SLOPE_LOW_HZ: Final[float] = 100.0
_SLOPE_HIGH_HZ: Final[float] = 5000.0
_MIN_SLOPE_BINS: Final[int] = 10

# Refuse to fit a slope when more than this fraction of the in-band LTAS
# bins fail to read — a sparse sample biases the regression and the
# value is no longer representative of the spectrum.
_MAX_SLOPE_BIN_DROP_RATIO: Final[float] = 0.2


def _ltas_spectral_slope(ltas: parselmouth.Data, nyquist_hz: float) -> float | None:
    high_hz = min(_SLOPE_HIGH_HZ, nyquist_hz)
    if high_hz <= _SLOPE_LOW_HZ:
        return None
    try:
        n_bins = int(praat.call(ltas, "Get number of bins"))
    except parselmouth.PraatError:
        logger.warning("LTAS slope: Get number of bins failed.", exc_info=True)
        return None

    freqs: list[float] = []
    values: list[float] = []
    in_band_bins = 0
    dropped_bins = 0
    for bin_index in range(1, n_bins + 1):
        try:
            freq_hz = float(praat.call(ltas, "Get frequency from bin number", bin_index))
        except parselmouth.PraatError:
            continue
        if not isfinite(freq_hz):
            continue
        if freq_hz < _SLOPE_LOW_HZ or freq_hz > high_hz:
            continue
        in_band_bins += 1
        try:
            value_db = float(praat.call(ltas, "Get value in bin", bin_index))
        except parselmouth.PraatError:
            dropped_bins += 1
            continue
        if not isfinite(value_db):
            dropped_bins += 1
            continue
        freqs.append(freq_hz)
        values.append(value_db)

    if in_band_bins > 0 and (dropped_bins / in_band_bins) > _MAX_SLOPE_BIN_DROP_RATIO:
        logger.warning(
            "LTAS slope: %d/%d in-band bins unreadable; refusing fit.",
            dropped_bins,
            in_band_bins,
        )
        return None

    if len(freqs) < _MIN_SLOPE_BINS:
        return None

    log2_freqs = np.log2(np.asarray(freqs))
    db_values = np.asarray(values)
    slope, _intercept = np.polyfit(log2_freqs, db_values, 1)
    if not isfinite(slope):
        return None
    return round(float(slope), 2)
