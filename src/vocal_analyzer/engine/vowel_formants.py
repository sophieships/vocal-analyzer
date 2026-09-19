"""Per-word formant extraction using transcript timestamps.

Given a transcript with word-level timing, this module extracts formant
values within each word's time window. This yields per-word resonance data
in addition to the whole-recording formant baseline.
"""

from __future__ import annotations

import logging
import math

import numpy as np
import parselmouth

from vocal_analyzer.engine.constants import LOW_SAMPLE_RATE_SKIP_HZ
from vocal_analyzer.engine.formant_analysis import (
    is_formant_within_ceiling,
    is_out_of_band_formant,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.voicing import (
    DEFAULT_VOICING_TOLERANCE_S,
    is_near_voiced_time,
    validate_voiced_times,
)
from vocal_analyzer.models.transcription import TranscriptSegment, VowelFormant

logger = logging.getLogger(__name__)


def extract_segment_formants(
    sound: parselmouth.Sound,
    segments: list[TranscriptSegment],
    voiced_times: np.ndarray,
    max_formant: float | None = None,
    pitch_median_hz: float | None = None,
    formant_obj: parselmouth.Formant | None = None,
    max_number_of_formants: int = 5,
    time_step: float = 0.01,
    voicing_tolerance_s: float = DEFAULT_VOICING_TOLERANCE_S,
    ceiling_hz: float | None = None,
) -> list[VowelFormant]:
    """Extract median F1/F2/F3 within each transcript segment's time window.

    For each word in the transcript, sample formant values at regular
    intervals between the word's start and end timestamps, gated to
    timestamps within ``voicing_tolerance_s`` of a voiced frame. This gives
    per-word resonance data that reflects only true phonation, not LPC
    artifacts in unvoiced regions.

    Args:
        sound: The audio to analyze.
        segments: Word-level transcript segments with timestamps.
        voiced_times: Sorted 1-D array of voiced-frame timestamps from the
            pitch tracker. **Required** — passing ``None`` is rejected
            because it would silently disable gating and let unvoiced LPC
            artifacts into the per-word formants. If a future caller has
            no voicing data, that's a bug in the caller, not a fallback.
            Pass ``np.array([])`` only to mean "no voiced frames in this
            recording" (every segment will become a placeholder row).
        max_formant: Optional manual maximum formant override.
        pitch_median_hz: Median F0 used for automatic ceiling selection.
        formant_obj: Optional precomputed Burg formant object to reuse.
        max_number_of_formants: Number of formants to track.
        time_step: Sampling interval in seconds within each segment.
        voicing_tolerance_s: Window in seconds around each voiced frame
            within which a sample counts as voiced.
        ceiling_hz: Burg ceiling that produced ``formant_obj``, used to
            discard out-of-band readings (see ``is_formant_within_ceiling``).
            Ignored when a local Burg object is built (its own ceiling is
            used); ``None`` with an external ``formant_obj`` means no upper
            guard.
    """
    validate_voiced_times(voiced_times)

    if sound.sampling_frequency < LOW_SAMPLE_RATE_SKIP_HZ or not segments:
        return []

    if formant_obj is None:
        analysis = prepare_formant_analysis(
            sound,
            pitch_median_hz=pitch_median_hz,
            max_formant=max_formant,
            max_number_of_formants=max_number_of_formants,
            optimize_ceiling=False,
        )
        formant_obj = analysis.formant
        plausibility_ceiling = analysis.formant_ceiling_hz
    else:
        plausibility_ceiling = math.inf if ceiling_hz is None else ceiling_hz

    results: list[VowelFormant] = []
    sound_duration = sound.get_total_duration()
    out_of_band = 0

    for seg in segments:
        if seg.end <= seg.start:
            continue

        f1_values: list[float] = []
        f2_values: list[float] = []
        f3_values: list[float] = []

        start = max(seg.start, 0.0)
        end = min(seg.end, sound_duration)
        if end <= start:
            continue

        t = start
        while t <= end:
            if not is_near_voiced_time(
                t,
                voiced_times,
                tolerance_s=voicing_tolerance_s,
            ):
                t += time_step
                continue

            for index, bucket in (
                (1, f1_values),
                (2, f2_values),
                (3, f3_values),
            ):
                value = formant_obj.get_value_at_time(index, t)
                if is_formant_within_ceiling(value, plausibility_ceiling):
                    bucket.append(value)
                elif is_out_of_band_formant(value, plausibility_ceiling):
                    out_of_band += 1

            t += time_step

        num_frames = max(len(f1_values), len(f2_values), len(f3_values))

        # When num_frames == 0 we still emit a placeholder row instead
        # of dropping the segment. The disagreement between Whisper
        # ("there is a word here") and the pitch tracker ("there are no
        # voiced frames in this window") is real and worth surfacing —
        # otherwise users see a per-word table that silently elides
        # transcribed words with no explanation, and debuggers can't
        # tell whether the gating logic, the pitch floor, or Whisper
        # itself is the cause. See issue #84 for the full reasoning.
        # Do NOT change this back to a silent `continue` — the
        # placeholder is the contract. Note that since #421 an all-voiced
        # segment can also reach num_frames == 0 when every reading is
        # out-of-band (a defective engine build); this function emits the
        # aggregate warning below in that case, so consult the logs to tell
        # the two causes apart rather than assuming a voicing disagreement.
        results.append(
            VowelFormant(
                segment=seg,
                f1_median=round(float(np.median(f1_values)), 1) if f1_values else None,
                f2_median=round(float(np.median(f2_values)), 1) if f2_values else None,
                f3_median=round(float(np.median(f3_values)), 1) if f3_values else None,
                num_frames=num_frames,
            )
        )

    if out_of_band:
        # One aggregate line, not per-sample. This path runs standalone in the
        # transcribe CLI and per-vowel-only web mode, where the whole-recording
        # sentinel does not, so it carries its own out-of-band signal (#421).
        logger.warning(
            "Discarded %d out-of-band formant reading(s) above the %.0f Hz Burg ceiling "
            "in per-word extraction; a nonzero count can indicate a defective Praat/BLAS "
            "build (see issue #421).",
            out_of_band,
            plausibility_ceiling,
        )

    return results
