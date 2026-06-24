"""Voice-quality feature extraction helpers.

Current source-quality measures use harmonic-amplitude differences with optional
formant correction. They do not model nasal pole-zero effects, so Simpson
(2012) remains an important limitation when interpreting H1/H2-derived values.

CPPS (smoothed cepstral peak prominence) measures vocal periodicity/clarity
via the cepstral domain (Hillenbrand & Houde 1996; Heman-Ackah et al. 2003).
It is more robust to recording conditions than H1-H2-based measures (Bridge2AI
Voice Consortium, Awan et al. 2024).

LTAS and perturbation helpers in this module are descriptive timbre complements;
they do not participate in the H1-H2 / CPPS preferred-metric ladder.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite, log10, pi
from numbers import Real
from statistics import median
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

from vocal_analyzer.models.results import PreferredMetricName, VoiceQualityResult

_MIN_AMPLITUDE = 1e-12
_MIN_SEARCH_RADIUS_HZ = 20.0
_SEARCH_RADIUS_RATIO = 0.25
# Minimum voiced frames required for a non-degenerate OLS regression when
# computing residual H1*.  Below this count the residuals are dominated by
# noise and the metric is not reported.
_MIN_FRAMES_FOR_RESIDUAL: Final[int] = 10
# Per-frame analysis window expressed in pitch periods, clamped to a
# physically reasonable duration range.
_FRAME_PERIODS = 5
_MIN_FRAME_DURATION_S = 0.025
_MAX_FRAME_DURATION_S = 0.050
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


def _extract_per_frame_h1_star_and_rms(
    sound: parselmouth.Sound,
    pitch_median_hz: float,
    voiced_times: np.ndarray,
    formants_and_bandwidths: list[tuple[float | None, float | None]],
) -> tuple[np.ndarray, np.ndarray]:
    """Return per-frame corrected H1* and RMS energy (dB) arrays over voiced frames.

    Each voiced time gets a Hanning-windowed FFT frame.  H1 amplitude is
    measured at *pitch_median_hz* and corrected with the supplied (median)
    formant/bandwidth pairs via ``_correct_harmonic_amplitude``.  RMS energy
    is computed in dB (``20 * log10(rms)``).

    Frames where either H1* or RMS is non-finite are excluded, so the two
    returned arrays are always the same length and contain only finite values.
    """
    samples = sound.values[0]
    sr = sound.sampling_frequency
    t_start = sound.xmin

    half_dur = (
        min(
            _MAX_FRAME_DURATION_S,
            max(_MIN_FRAME_DURATION_S, _FRAME_PERIODS / pitch_median_hz),
        )
        / 2.0
    )

    search_radius_hz = max(_MIN_SEARCH_RADIUS_HZ, pitch_median_hz * _SEARCH_RADIUS_RATIO)

    h1_star_list: list[float] = []
    rms_db_list: list[float] = []

    for t in voiced_times:
        t_f = float(t)
        start_idx = max(0, int((t_f - half_dur - t_start) * sr))
        end_idx = min(len(samples), int((t_f + half_dur - t_start) * sr))
        frame = samples[start_idx:end_idx]
        if len(frame) < 4:
            continue

        window = np.hanning(len(frame))
        windowed = frame * window

        rms = float(np.sqrt(np.mean(windowed**2)))
        if rms <= _MIN_AMPLITUDE:
            continue
        rms_db = 20.0 * log10(rms)

        fft_vals = np.fft.rfft(windowed)
        magnitudes = np.abs(fft_vals)
        freqs = np.fft.rfftfreq(len(windowed), d=1.0 / sr)

        raw_h1_db = _peak_amplitude_db_from_fft(
            magnitudes,
            freqs,
            pitch_median_hz,
            search_radius_hz,
        )
        h1_star_db = _correct_harmonic_amplitude(
            raw_h1_db,
            pitch_median_hz,
            formants_and_bandwidths,
        )

        if h1_star_db is not None and isfinite(h1_star_db) and isfinite(rms_db):
            h1_star_list.append(h1_star_db)
            rms_db_list.append(rms_db)

    return np.array(h1_star_list), np.array(rms_db_list)


def _compute_residual_h1_star(
    h1_star_values: np.ndarray,
    rms_db_values: np.ndarray,
) -> float | None:
    """Regress H1* on RMS energy and return the median residual.

    Implements the residual H1* measure from Chai & Garellek (2022): ordinary
    least-squares regression of per-frame corrected H1* on per-frame RMS
    energy, with the median of the residuals as the speaker-level summary.
    Removing the energy-dependent component yields a voice-quality indicator
    that is more robust than H1*-H2* for high-pitched voices.

    Returns ``None`` when there are too few frames (< ``_MIN_FRAMES_FOR_RESIDUAL``),
    when the regression is degenerate (rank-deficient design matrix or
    near-zero variance in RMS), or when the SVD solver fails to converge.
    """
    if len(h1_star_values) < _MIN_FRAMES_FOR_RESIDUAL:
        logger.debug(
            "Residual H1* unavailable: only %d frames (need %d).",
            len(h1_star_values),
            _MIN_FRAMES_FOR_RESIDUAL,
        )
        return None
    if np.std(rms_db_values) < 1e-6:
        logger.debug(
            "Residual H1* unavailable: near-zero RMS variance (%.2e).",
            float(np.std(rms_db_values)),
        )
        return None

    design = np.column_stack([np.ones(len(rms_db_values)), rms_db_values])
    try:
        result = np.linalg.lstsq(design, h1_star_values, rcond=None)
    except np.linalg.LinAlgError:
        logger.warning(
            "Residual H1* regression did not converge (LinAlgError).",
            exc_info=True,
        )
        return None
    coefficients = result[0]
    rank = result[2]
    if rank < 2:
        logger.debug(
            "Residual H1* unavailable: rank-deficient design matrix (rank=%d).",
            rank,
        )
        return None

    residuals = h1_star_values - design @ coefficients
    med = float(np.median(residuals))
    if not isfinite(med):
        logger.warning(
            "Residual H1* regression produced non-finite median (%.3f).",
            med,
        )
        return None
    return round(med, 2)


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


def extract_corrected_voice_quality(
    sound: parselmouth.Sound,
    *,
    pitch_median_hz: float,
    formant: parselmouth.Formant | None,
    voiced_times: np.ndarray,
) -> VoiceQualityResult | None:
    """Extract voice-quality measures (raw and, where possible, corrected) from one spectrum."""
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
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality unavailable: spectrum computation failed.",
            exc_info=True,
        )
        return None

    if formant is None or len(voiced_times) == 0:
        if raw_h1_h2_db is None:
            return None
        if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
            return VoiceQualityResult(
                raw_h1_h2_db=raw_h1_h2_db,
                raw_h1_h2_suppressed_at_high_f0=True,
            )
        return VoiceQualityResult(
            raw_h1_h2_db=raw_h1_h2_db,
            preferred_metric="raw_h1_h2",
        )

    try:
        f1_median, f2_median, f3_median = _extract_median_formants(formant, voiced_times)
        b1_median, b2_median, b3_median = _extract_median_bandwidths(formant, voiced_times)

        corrected_h1_amplitude_db = _correct_harmonic_amplitude(
            raw_h1_amplitude_db,
            pitch_median_hz,
            [(f1_median, b1_median), (f2_median, b2_median)],
        )
        corrected_h2_amplitude_db = _correct_harmonic_amplitude(
            raw_h2_amplitude_db,
            second_harmonic_hz,
            [(f1_median, b1_median), (f2_median, b2_median)],
        )
        corrected_h1_h2_db = (
            round(corrected_h1_amplitude_db - corrected_h2_amplitude_db, 2)
            if corrected_h1_amplitude_db is not None and corrected_h2_amplitude_db is not None
            else None
        )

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

        h1_star_frames, rms_frames = _extract_per_frame_h1_star_and_rms(
            sound,
            pitch_median_hz,
            voiced_times,
            [(f1_median, b1_median), (f2_median, b2_median)],
        )
        residual_h1_db = _compute_residual_h1_star(h1_star_frames, rms_frames)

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
    except parselmouth.PraatError:
        logger.warning(
            "Voice quality: correction failed; returning raw H1-H2 only.",
            exc_info=True,
        )
        if raw_h1_h2_db is not None:
            if pitch_median_hz > HIGH_F0_SUPPRESSION_HZ:
                return VoiceQualityResult(
                    raw_h1_h2_db=raw_h1_h2_db,
                    raw_h1_h2_suppressed_at_high_f0=True,
                    correction_failed=True,
                )
            return VoiceQualityResult(
                raw_h1_h2_db=raw_h1_h2_db,
                preferred_metric="raw_h1_h2",
                correction_failed=True,
            )
        return None


# ── LTAS-derived measures ─────────────────────────────────────────────
#
# Long-Term Average Spectrum (LTAS) summarises a recording's overall
# spectral balance from one Praat-averaged spectral estimate. Three
# derived scalars complement the per-frame voice-quality metrics above:
#
# * Alpha ratio (Frokjaer-Jensen & Prytz 1976; Nordenberg & Sundberg 2004)
# * Hammarberg index (Hammarberg, Fritzell, Gauffin, Sundberg, Wedin 1980)
# * Spectral slope (linear fit of LTAS magnitudes vs log2(f))
#
# All are descriptive cues; none participates in the preferred-metric
# chain on ``VoiceQualityResult``.

# 100 Hz is Praat's default LTAS bandwidth and the convention used in the
# Sundberg / Nordenberg LTAS literature, so values stay comparable with
# published normative data.
_LTAS_BANDWIDTH_HZ: Final[float] = 100.0
_ALPHA_LOW_BAND_HZ: Final[tuple[float, float]] = (50.0, 1000.0)
_ALPHA_HIGH_BAND_HZ: Final[tuple[float, float]] = (1000.0, 5000.0)
_HAMMARBERG_LOW_BAND_HZ: Final[tuple[float, float]] = (0.0, 2000.0)
_HAMMARBERG_HIGH_BAND_HZ: Final[tuple[float, float]] = (2000.0, 5000.0)
_SLOPE_LOW_HZ: Final[float] = 100.0
_SLOPE_HIGH_HZ: Final[float] = 5000.0
_MIN_SLOPE_BINS: Final[int] = 10


@dataclass(frozen=True)
class LtasMeasures:
    """LTAS-derived voice-quality scalars in dB (or dB/octave for slope)."""

    alpha_ratio_db: float | None
    hammarberg_index_db: float | None
    spectral_slope_db_per_oct: float | None

    def __post_init__(self) -> None:
        for name in (
            "alpha_ratio_db",
            "hammarberg_index_db",
            "spectral_slope_db_per_oct",
        ):
            value = getattr(self, name)
            if value is not None and not isfinite(value):
                raise ValueError(f"{name} must be finite when provided")


@dataclass(frozen=True)
class PerturbationMeasures:
    """Cycle-to-cycle perturbation measures as descriptive percentages."""

    jitter_local_percent: float | None
    shimmer_local_percent: float | None

    def __post_init__(self) -> None:
        for name in ("jitter_local_percent", "shimmer_local_percent"):
            value = getattr(self, name)
            if value is not None and (not isfinite(value) or value < 0.0):
                raise ValueError(f"{name} must be finite and non-negative when provided")


def extract_ltas_measures(sound: parselmouth.Sound) -> LtasMeasures | None:
    """Compute LTAS alpha ratio, Hammarberg index, and spectral slope.

    Returns ``None`` when the Praat LTAS call itself raises (e.g. an
    invalid sound argument). Individual measures may still be ``None``
    when their target band exceeds Nyquist on a low-sample-rate
    recording or when an inner band/bin call fails.
    """
    nyquist_hz = sound.sampling_frequency / 2.0
    try:
        ltas = praat.call(sound, "To Ltas", _LTAS_BANDWIDTH_HZ)
    except (parselmouth.PraatError, TypeError):
        logger.warning("LTAS unavailable: To Ltas failed.", exc_info=True)
        return None

    alpha_low_db = _ltas_band_mean(ltas, _ALPHA_LOW_BAND_HZ, nyquist_hz)
    alpha_high_db = _ltas_band_mean(ltas, _ALPHA_HIGH_BAND_HZ, nyquist_hz)
    alpha_ratio_db = (
        round(alpha_high_db - alpha_low_db, 2)
        if alpha_low_db is not None and alpha_high_db is not None
        else None
    )

    hammarberg_low_db = _ltas_band_max(ltas, _HAMMARBERG_LOW_BAND_HZ, nyquist_hz)
    hammarberg_high_db = _ltas_band_max(ltas, _HAMMARBERG_HIGH_BAND_HZ, nyquist_hz)
    hammarberg_index_db = (
        round(hammarberg_low_db - hammarberg_high_db, 2)
        if hammarberg_low_db is not None and hammarberg_high_db is not None
        else None
    )

    spectral_slope_db_per_oct = _ltas_spectral_slope(ltas, nyquist_hz)

    return LtasMeasures(
        alpha_ratio_db=alpha_ratio_db,
        hammarberg_index_db=hammarberg_index_db,
        spectral_slope_db_per_oct=spectral_slope_db_per_oct,
    )


# Praat jitter/shimmer defaults for period and amplitude acceptance.
_PERTURBATION_MIN_PERIOD_S: Final[float] = 0.0001
_PERTURBATION_MAX_PERIOD_S: Final[float] = 0.02
_JITTER_MAX_PERIOD_FACTOR: Final[float] = 1.3
_SHIMMER_MAX_PERIOD_FACTOR: Final[float] = 1.3
_SHIMMER_MAX_AMPLITUDE_FACTOR: Final[float] = 1.6


def extract_perturbation_measures(
    sound: parselmouth.Sound,
    *,
    pitch_floor_hz: float,
    pitch_ceiling_hz: float,
) -> PerturbationMeasures | None:
    """Return local jitter and shimmer as percentages.

    These Praat perturbation measures require a usable periodic point process.
    They are reported as descriptive cycle-to-cycle acoustic cues and do not
    participate in the H1-H2 / CPPS preferred-metric ladder. When only one
    Praat measure is readable, the readable value is returned and the other
    field stays ``None``; the analyzer marks perturbation unavailable only
    when both fields are missing.
    """
    if (
        not isfinite(pitch_floor_hz)
        or not isfinite(pitch_ceiling_hz)
        or pitch_floor_hz <= 0.0
        or pitch_ceiling_hz <= pitch_floor_hz
    ):
        logger.debug(
            "Perturbation unavailable: invalid pitch bounds floor=%.3f ceiling=%.3f.",
            pitch_floor_hz,
            pitch_ceiling_hz,
        )
        return None

    try:
        point_process = praat.call(
            sound,
            "To PointProcess (periodic, cc)",
            pitch_floor_hz,
            pitch_ceiling_hz,
        )
    except (parselmouth.PraatError, TypeError):
        logger.warning(
            "Perturbation unavailable: point-process extraction failed.",
            exc_info=True,
        )
        return None

    jitter_percent = _praat_fraction_to_percent(
        lambda: praat.call(
            point_process,
            "Get jitter (local)",
            0.0,
            0.0,
            _PERTURBATION_MIN_PERIOD_S,
            _PERTURBATION_MAX_PERIOD_S,
            _JITTER_MAX_PERIOD_FACTOR,
        ),
        "jitter",
    )
    shimmer_percent = _praat_fraction_to_percent(
        lambda: praat.call(
            [sound, point_process],
            "Get shimmer (local)",
            0.0,
            0.0,
            _PERTURBATION_MIN_PERIOD_S,
            _PERTURBATION_MAX_PERIOD_S,
            _SHIMMER_MAX_PERIOD_FACTOR,
            _SHIMMER_MAX_AMPLITUDE_FACTOR,
        ),
        "shimmer",
    )
    if jitter_percent is None and shimmer_percent is None:
        return None
    return PerturbationMeasures(
        jitter_local_percent=jitter_percent,
        shimmer_local_percent=shimmer_percent,
    )


def _praat_fraction_to_percent(
    call: Callable[[], object],
    label: str,
) -> float | None:
    try:
        raw_value = call()
    except parselmouth.PraatError:
        logger.debug(
            "Perturbation %s unavailable: Praat call failed.",
            label,
            exc_info=True,
        )
        return None
    if not isinstance(raw_value, Real):
        logger.debug("Perturbation %s returned non-numeric value %r.", label, raw_value)
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError, OverflowError):
        logger.debug(
            "Perturbation %s unavailable: Praat call failed.",
            label,
            exc_info=True,
        )
        return None
    if not isfinite(value) or value < 0.0:
        logger.debug("Perturbation %s returned unusable value %.3f.", label, value)
        return None
    return round(value * 100.0, 3)


# Refuse to fit a slope when more than this fraction of the in-band LTAS
# bins fail to read — a sparse sample biases the regression and the
# value is no longer representative of the spectrum.
_MAX_SLOPE_BIN_DROP_RATIO: Final[float] = 0.2


def _ltas_band_mean(
    ltas: parselmouth.Data,
    band_hz: tuple[float, float],
    nyquist_hz: float,
) -> float | None:
    low, high = band_hz
    if high > nyquist_hz:
        return None
    try:
        value = praat.call(ltas, "Get mean", low, high, "energy")
    except parselmouth.PraatError:
        logger.warning(
            "LTAS band mean failed for [%g, %g] Hz.",
            low,
            high,
            exc_info=True,
        )
        return None
    if value is None or not isfinite(value):
        logger.debug(
            "LTAS band mean returned non-finite value %r for [%g, %g] Hz.",
            value,
            low,
            high,
        )
        return None
    return float(value)


def _ltas_band_max(
    ltas: parselmouth.Data,
    band_hz: tuple[float, float],
    nyquist_hz: float,
) -> float | None:
    low, high = band_hz
    if high > nyquist_hz:
        return None
    try:
        value = praat.call(ltas, "Get maximum", low, high, "Parabolic")
    except parselmouth.PraatError:
        logger.warning(
            "LTAS band maximum failed for [%g, %g] Hz.",
            low,
            high,
            exc_info=True,
        )
        return None
    if value is None or not isfinite(value):
        logger.debug(
            "LTAS band max returned non-finite value %r for [%g, %g] Hz.",
            value,
            low,
            high,
        )
        return None
    return float(value)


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
