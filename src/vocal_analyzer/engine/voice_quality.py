"""Voice-quality extraction: CPPS here, the rest in sibling modules.

Current source-quality measures use harmonic-amplitude differences with optional
formant correction. They do not model nasal pole-zero effects, so Simpson
(2012) remains an important limitation when interpreting H1/H2-derived values.

CPPS (smoothed cepstral peak prominence) measures vocal periodicity/clarity
via the cepstral domain (Hillenbrand & Houde 1996; Heman-Ackah et al. 2003).
It is more robust to recording conditions than H1-H2-based measures (Bridge2AI
Voice Consortium, Awan et al. 2024).

The correction-stage assembly (formant-corrected H1-H2/H1-A3,
preferred-metric selection) is in ``voice_quality_correction``; the LTAS and
perturbation measures are in ``voice_quality_perturbation``, with the LTAS
band helpers in ``voice_quality_spectra``. The low-level harmonic-correction
and LTAS-slope primitives they use are in ``voice_quality_primitives``. This
module keeps CPPS and re-exports the public entry points of the sibling modules.
"""

from __future__ import annotations

import logging
from math import floor, fsum, isfinite
from typing import Final

import numpy as np
import parselmouth
from parselmouth import praat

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

logger = logging.getLogger(__name__)


# ── CPPS (smoothed cepstral peak prominence) ─────────────────────────
#
# Praat's "Get CPPS" parameters (Hillenbrand & Houde 1996, smoothed
# variant by Heman-Ackah et al. 2003; smoothing windows and peak-search
# settings match Buckley, Abur & Stepp 2023, Method — Data Analysis: Praat):
#   pitch_floor/ceiling:        60-330 Hz quefrency search band
#   time_averaging_window:      0.01 s  (Buckley, Abur & Stepp 2023)
#   quefrency_averaging_window: 0.001 s (Buckley, Abur & Stepp 2023)
#   tolerance:                  0.05 (fraction around the peak)
#   trend_line:                 0.001-0.0 s with "Robust" fit and this
#                               project's "Exponential decay" line type
#                               (Buckley, Abur & Stepp 2023 used "Straight")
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
_CPPS_TREND: Final[tuple[float, float, str, str]] = (0.001, 0.0, "Exponential decay", "Robust")

# "To PowerCepstrogram" parameters. Praat resamples to twice the maximum
# frequency (10 kHz) and analyses a 0.1 s Gaussian window (six periods of
# the pitch floor) every 2 ms: 1000 samples per window, 20 per step.
_CPPS_TIME_STEP: Final[float] = 0.002
_CPPS_MAXIMUM_FREQUENCY_HZ: Final[float] = 5000.0
_CPPS_PRE_EMPHASIS_HZ: Final[float] = 50.0
_CPPS_SAMPLING_FREQUENCY_HZ: Final[float] = 2.0 * _CPPS_MAXIMUM_FREQUENCY_HZ
_CPPS_WINDOW_DURATION: Final[float] = 2.0 * (3.0 / _CPPS_PITCH_FLOOR_HZ)
_CPPS_WINDOW_SAMPLES: Final[int] = round(_CPPS_WINDOW_DURATION * _CPPS_SAMPLING_FREQUENCY_HZ)
_CPPS_STEP_SAMPLES: Final[int] = round(_CPPS_TIME_STEP * _CPPS_SAMPLING_FREQUENCY_HZ)

# The cepstrogram is a 513-quefrency by 500-frames-per-second matrix of
# doubles (about 4 MB per second of audio), and Praat's "Get CPPS" holds
# three of them. Recordings longer than one chunk are analyzed a chunk of
# frames at a time, so cepstrogram memory stays bounded however long the
# recording is (the resample and the per-frame values still grow with it).
# Each chunk carries enough extra frames on both sides that the 10 ms time
# smoothing (five frames, reaching four frames out) never sees a chunk edge.
_CPPS_CHUNK_FRAMES: Final[int] = 5000
_CPPS_CHUNK_MARGIN_FRAMES: Final[int] = 25
# Unread samples before each chunk's first window. With this lead and one
# more trailing sample, a chunk's length exceeds its windows' span by 9
# samples: odd, so Praat places every window on a whole sample (no rounding
# tie), and under one step, so Praat counts exactly the intended frames.
_CPPS_CHUNK_LEAD_SAMPLES: Final[int] = 4


def extract_cpps(
    sound: parselmouth.Sound,
) -> float | None:
    """Return smoothed cepstral peak prominence (CPPS) in dB.

    CPPS measures vocal periodicity — higher values indicate clearer,
    more periodic voicing.  Normative range for healthy voice is roughly
    13-18 dB (Hillenbrand & Houde 1996); breathy or dysphonic voices
    score lower.

    The value is the mean per-frame CPP of Praat's "Get CPPS". Recordings
    longer than one chunk are computed chunk by chunk on the same frames
    (see :func:`_chunked_cpps_frame_values`).

    Returns ``None`` when the Praat cepstral pipeline fails (e.g. silent
    or very short audio).
    """
    try:
        frame_count, first_time = _cpps_frame_grid(sound)
        if frame_count <= _CPPS_CHUNK_FRAMES:
            cepstrogram = praat.call(
                sound,
                "To PowerCepstrogram",
                _CPPS_PITCH_FLOOR_HZ,
                _CPPS_TIME_STEP,
                _CPPS_MAXIMUM_FREQUENCY_HZ,
                _CPPS_PRE_EMPHASIS_HZ,
            )
            frame_values = _cpps_frame_values(cepstrogram)
        else:
            frame_values = _chunked_cpps_frame_values(
                sound, frame_count, first_time, _CPPS_CHUNK_FRAMES
            )
    except (parselmouth.PraatError, TypeError, ValueError, OverflowError):
        logger.warning(
            "CPPS extraction failed.",
            exc_info=True,
        )
        return None
    return _stored_cpps_db(frame_values)


def _stored_cpps_db(frame_values: np.ndarray) -> float | None:
    """Return the CPPS that ``extract_cpps`` stores for these per-frame values.

    The mean over frames, rounded to 0.01 dB, or ``None`` when a frame is
    undefined or the mean is not a positive number (silence, for example).
    """
    if np.isnan(frame_values).any():
        logger.debug("CPPS has undefined frames; returning None.")
        return None
    cpps_db = fsum(frame_values) / len(frame_values)
    if not isfinite(cpps_db):
        logger.debug("CPPS is non-finite (%.3f); returning None.", cpps_db)
        return None
    if cpps_db <= 0.0:
        logger.debug("CPPS is non-positive (%.3f); returning None.", cpps_db)
        return None
    return round(cpps_db, 2)


def _cpps_frame_grid(sound: parselmouth.Sound) -> tuple[int, float]:
    """Return the frame count and first frame time of Praat's cepstrogram.

    Mirrors ``Sampled_shortTermAnalysis`` on the original sound, which is
    what "To PowerCepstrogram" calls before resampling. A recording shorter
    than the window is analyzed as one frame.
    """
    duration = sound.dx * sound.n_samples
    window = min(_CPPS_WINDOW_DURATION, duration)
    frame_count = floor((duration - window) / _CPPS_TIME_STEP) + 1
    midpoint = sound.x1 - 0.5 * sound.dx + 0.5 * duration
    first_time = midpoint - 0.5 * (frame_count * _CPPS_TIME_STEP) + 0.5 * _CPPS_TIME_STEP
    return frame_count, first_time


def _cpps_first_window(
    sound: parselmouth.Sound, resampled: parselmouth.Sound, first_time: float
) -> tuple[int, bool]:
    """Return where the first CPPS window starts in the 10 kHz resample, and whether it ties.

    The first value is the 1-based index of the window's first sample. The
    second is true when the window start falls halfway between two samples,
    where Praat's choice is floating-point rounding and the chunks take the
    later sample. The window is Praat's: shortened to the recording when the
    recording is shorter than it.
    """
    window = min(_CPPS_WINDOW_DURATION, sound.dx * sound.n_samples)
    position = (first_time - 0.5 * window - resampled.x1) / resampled.dx + 1.0
    # The tolerance treats rounding noise around a half sample as a tie.
    window_ties = abs(position - floor(position) - 0.5) < 1e-6
    return floor(position + 0.5 + 1e-6), window_ties


def _cpps_frame_values(cepstrogram: parselmouth.Data) -> np.ndarray:
    """Return per-frame CPP in dB, computed as Praat's "Get CPPS" does.

    Subtracts the trend in place, where "Get CPPS" subtracts it from a copy;
    the values are the same and one cepstrogram-sized copy is saved.
    """
    praat.call(cepstrogram, "Subtract trend (in-place)", *_CPPS_TREND)
    smoothed = praat.call(
        cepstrogram,
        "Smooth",
        _CPPS_TIME_AVERAGING_WINDOW,
        _CPPS_QUEFRENCY_AVERAGING_WINDOW,
    )
    table = praat.call(
        smoothed,
        "To Table (peak prominence)",
        _CPPS_PITCH_FLOOR_HZ,
        _CPPS_PITCH_CEILING_HZ,
        _CPPS_TOLERANCE,
        "Parabolic",
        *_CPPS_TREND,
    )
    # Columns: time, quefrency, cpp, f0, rnr.
    return np.array(praat.call(table, "Down to Matrix").values[:, 2])


def _chunked_cpps_frame_values(
    sound: parselmouth.Sound, frame_count: int, first_time: float, chunk_frames: int
) -> np.ndarray:
    """Return the per-frame CPP of the whole recording, ``chunk_frames`` at a time.

    ``frame_count`` and ``first_time`` come from :func:`_cpps_frame_grid`,
    so the frames are the ones Praat analyses. The whole recording is
    resampled once, as Praat does, and each chunk is a 10 kHz slice of that
    resample. Praat pre-emphasizes each chunk itself, so every sample a
    window reads has the value it has in the whole-recording analysis (a
    chunk's first sample, which lacks its predecessor, is never read).
    Samples outside the recording are zero, as Praat's frame copy makes them.

    Every window starts a whole number of 10 kHz samples from the resample's
    first sample, except when the resample has an even sample count: then
    every window start falls exactly halfway between two samples, and
    Praat's whole-recording choice between them is decided per frame by
    floating-point rounding, which differs between Praat builds. Here the tie
    always goes to the later sample, the direction of Praat's own rounding
    rule, so the mean can differ from Praat's on those recordings
    (``docs/design/chunked-cpps.md``).
    """
    if sound.dx * sound.n_samples < _CPPS_WINDOW_DURATION:
        # Praat shortens the window to the recording; chunks assume the full one.
        raise ValueError("chunked CPPS needs a recording at least one window long")
    resampled = sound.resample(_CPPS_SAMPLING_FREQUENCY_HZ, 50)
    samples = resampled.values[0]
    first_window_start, _ = _cpps_first_window(sound, resampled, first_time)

    values = np.empty(frame_count)
    for first in range(0, frame_count, chunk_frames):
        last = min(first + chunk_frames, frame_count)
        lo = max(0, first - _CPPS_CHUNK_MARGIN_FRAMES)
        hi = min(frame_count, last + _CPPS_CHUNK_MARGIN_FRAMES)
        length = (
            _CPPS_WINDOW_SAMPLES
            + _CPPS_STEP_SAMPLES * (hi - lo - 1)
            + 2 * _CPPS_CHUNK_LEAD_SAMPLES
            + 1
        )
        # 0-based index into ``samples`` of the chunk's first sample.
        begin = first_window_start - 1 + _CPPS_STEP_SAMPLES * lo - _CPPS_CHUNK_LEAD_SAMPLES
        chunk = np.zeros(length)
        inside_begin = max(begin, 0)
        inside_end = min(begin + length, len(samples))
        if inside_end > inside_begin:
            chunk[inside_begin - begin : inside_end - begin] = samples[inside_begin:inside_end]
        chunk_sound = parselmouth.Sound(
            chunk,
            sampling_frequency=_CPPS_SAMPLING_FREQUENCY_HZ,
            start_time=resampled.x1 - 0.5 * resampled.dx + begin * resampled.dx,
        )
        cepstrogram = praat.call(
            chunk_sound,
            "To PowerCepstrogram",
            _CPPS_PITCH_FLOOR_HZ,
            _CPPS_TIME_STEP,
            _CPPS_MAXIMUM_FREQUENCY_HZ,
            _CPPS_PRE_EMPHASIS_HZ,
        )
        values[first:last] = _cpps_frame_values(cepstrogram)[first - lo : last - lo]
    return values
