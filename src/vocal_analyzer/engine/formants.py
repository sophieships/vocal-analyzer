"""Formant frequency extraction (F1-F4), dispersion, and VTL estimation.

Provides whole-recording median formants and per-vowel-segment formant
analysis. Whole-recording formant dispersion follows the Reby & McComb
(2003) regression method, and vocal tract length is derived from that
dispersion using the Fitch (1997) formula.

Notes:
- Reby & McComb's original regression framing came from deer vocal-tract work,
  so the dispersion estimate is best treated as a practical resonance proxy
  rather than a direct anatomical measurement in humans.
- The app keeps whole-recording medians for continuity and benchmark history,
  while the per-vowel path is additive descriptive detail.
- F3 and especially F4 are less stable than F1/F2 in higher-F0 or sparse-voicing
  material, so downstream consumers should treat them cautiously.
"""

from __future__ import annotations

import logging
import math

import numpy as np
import parselmouth

# Re-exported from the stdlib-only leaf ``engine.analysis_types`` so the CLI can
# annotate its typer options without importing this parselmouth-backed module.
from vocal_analyzer.engine.analysis_types import (
    FormantAnalysisMode as FormantAnalysisMode,
)
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    is_formant_within_ceiling,
    is_out_of_band_formant,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo
from vocal_analyzer.engine.vowel_segments import (
    compute_weighted_formants,
    detect_vowel_segments,
    measure_aligned_vowel_segments,
    summarize_by_vowel_class,
)
from vocal_analyzer.models.acoustics import (
    MAX_CREDIBLE_VTL_CM,
    VTL_SPEED_OF_SOUND_CM_S,
)
from vocal_analyzer.models.results import (
    FormantAggregate,
    FormantResult,
    PerVowelEvidence,
    PerVowelFormantAnalysis,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.models.timeline import AlignedVowelSegment

logger = logging.getLogger(__name__)


def _compute_formant_dispersion_hz(
    *,
    f1: float | None,
    f2: float | None,
    f3: float | None,
    f4: float | None,
) -> float | None:
    """Estimate overall formant spacing from whole-recording medians.

    Uses a least-squares slope over the available formant indices. We require
    at least three usable formants so sparse legacy payloads do not overstate
    precision.
    """
    points = [
        (1.0, f1),
        (2.0, f2),
        (3.0, f3),
        (4.0, f4),
    ]
    usable = [(index, value) for index, value in points if value is not None and value > 0]
    if len(usable) < 3:
        return None

    indices = np.array([index for index, _ in usable], dtype=float)
    values = np.array([value for _, value in usable], dtype=float)
    slope, _intercept = np.polyfit(indices, values, deg=1)
    if not math.isfinite(slope) or slope <= 0:
        return None
    dispersion_hz = round(float(slope), 1)
    if dispersion_hz <= 0:
        return None
    return dispersion_hz


def _dispersion_and_vtl(
    formant_dispersion_hz: float | None,
) -> tuple[float | None, float | None]:
    """Pair a dispersion estimate with its implied vocal tract length.

    The two are one measurement in different units, and the result model
    enforces that they are present together or both omitted. An implausible
    VTL means the dispersion estimate itself is not credible (typically
    clustered formant medians from noisy material), so both are discarded
    rather than letting a half-populated pair crash the analysis.
    """
    if formant_dispersion_hz is None or formant_dispersion_hz <= 0:
        return None, None
    vtl_cm = round(VTL_SPEED_OF_SOUND_CM_S / (2.0 * formant_dispersion_hz), 2)
    if vtl_cm > MAX_CREDIBLE_VTL_CM:
        logger.warning(
            "Discarding implausible VTL %.2f cm (and its dispersion %.3f Hz).",
            vtl_cm,
            formant_dispersion_hz,
        )
        return None, None
    return formant_dispersion_hz, vtl_cm


def extract_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    pitch_median_hz: float | None = None,
    max_formant: float | None = None,
    max_number_of_formants: int = 5,
    mode: FormantAnalysisMode = "both",
    optimize_ceiling: bool = True,
    analysis: PreparedFormantAnalysis | None = None,
    aligned_vowel_segments: list[AlignedVowelSegment] | None = None,
) -> FormantResult:
    """Extract formants using whole-recording, per-vowel, or both modes.

    Whole-recording analysis preserves the historical voiced-frame median
    algorithm. Per-vowel analysis detects vowel nuclei and computes a
    stability-weighted aggregate across detected segments.
    """
    if mode not in ("whole", "per_vowel", "both"):
        raise ValueError(f"Unsupported formant mode: {mode}")

    analysis = analysis or prepare_formant_analysis(
        sound,
        pitch_median_hz=pitch_median_hz,
        max_formant=max_formant,
        max_number_of_formants=max_number_of_formants,
        optimize_ceiling=optimize_ceiling,
        voiced_times=voiced_info.voiced_times,
    )

    whole_recording = None
    if mode in ("whole", "both"):
        whole_recording = extract_whole_recording_formants(
            voiced_info,
            analysis=analysis,
        )

    per_vowel = None
    if mode in ("per_vowel", "both"):
        per_vowel = extract_per_vowel_formants(
            sound,
            voiced_info,
            analysis=analysis,
            aligned_vowel_segments=aligned_vowel_segments,
        )

    return FormantResult(
        whole_recording=whole_recording,
        per_vowel=per_vowel,
    )


def extract_whole_recording_formants(
    voiced_info: VoicedFrameInfo,
    *,
    analysis: PreparedFormantAnalysis,
) -> WholeRecordingFormantAnalysis:
    """Extract median F1, F2, F3, and F4 over all voiced frames.

    Used for compatibility, benchmarking continuity, and comparison with
    the segmented per-vowel analysis.
    """
    if len(voiced_info.voiced_times) == 0:
        return WholeRecordingFormantAnalysis(
            f1_median=0.0,
            f2_median=0.0,
            f3_median=0.0,
            num_voiced_frames=0,
            formant_ceiling_hz=analysis.formant_ceiling_hz,
        )

    formant = analysis.formant
    ceiling_hz = analysis.formant_ceiling_hz

    f1_values: list[float] = []
    f2_values: list[float] = []
    f3_values: list[float] = []
    f4_values: list[float] = []
    out_of_band = 0

    for t in voiced_info.voiced_times:
        for index, bucket in ((1, f1_values), (2, f2_values), (3, f3_values), (4, f4_values)):
            value = formant.get_value_at_time(index, t)
            if is_formant_within_ceiling(value, ceiling_hz):
                bucket.append(value)
            elif is_out_of_band_formant(value, ceiling_hz):
                out_of_band += 1

    if out_of_band:
        # One aggregate line rather than per-sample spam. Above-ceiling readings
        # are physically impossible, so a nonzero count on the whole-recording
        # path — the continuity/benchmark baseline, computed in the default
        # "both" and "whole" modes — flags a defective Praat/BLAS build rather
        # than ordinary sparse voicing (see issue #421 and the VTL-discard
        # precedent below). The per-word extractor independently counts and
        # warns about discarded readings using the selected analysis ceiling.
        logger.warning(
            "Discarded %d out-of-band formant reading(s) above the %.0f Hz Burg ceiling; "
            "a nonzero count can indicate a defective Praat/BLAS build (see issue #421).",
            out_of_band,
            ceiling_hz,
        )

    f1_median = round(float(np.median(f1_values)), 1) if f1_values else 0.0
    f2_median = round(float(np.median(f2_values)), 1) if f2_values else 0.0
    f3_median = round(float(np.median(f3_values)), 1) if f3_values else 0.0
    f4_median = round(float(np.median(f4_values)), 1) if f4_values else None
    formant_dispersion_hz, vtl_cm = _dispersion_and_vtl(
        _compute_formant_dispersion_hz(
            f1=f1_median if f1_values else None,
            f2=f2_median if f2_values else None,
            f3=f3_median if f3_values else None,
            f4=f4_median,
        )
    )

    return WholeRecordingFormantAnalysis(
        f1_median=f1_median,
        f2_median=f2_median,
        f3_median=f3_median,
        num_voiced_frames=len(voiced_info.voiced_times),
        f4_median=f4_median,
        formant_ceiling_hz=analysis.formant_ceiling_hz,
        formant_dispersion_hz=formant_dispersion_hz,
        vtl_cm=vtl_cm,
    )


def extract_per_vowel_formants(
    sound: parselmouth.Sound,
    voiced_info: VoicedFrameInfo,
    *,
    analysis: PreparedFormantAnalysis,
    aligned_vowel_segments: list[AlignedVowelSegment] | None = None,
) -> PerVowelFormantAnalysis | None:
    """Extract stability-weighted formants from detected vowel segments."""
    if len(voiced_info.voiced_times) == 0:
        return None

    try:
        if aligned_vowel_segments:
            segments = measure_aligned_vowel_segments(
                aligned_vowel_segments,
                voiced_info,
                analysis.formant,
                sound_duration=sound.get_total_duration(),
                ceiling_hz=analysis.formant_ceiling_hz,
            )
        else:
            segments = detect_vowel_segments(
                sound,
                voiced_info,
                formant=analysis.formant,
                ceiling_hz=analysis.formant_ceiling_hz,
            )
    except parselmouth.PraatError as exc:
        logger.warning("Per-vowel formant analysis unavailable: %s", exc)
        return None
    if not segments:
        logger.info("Per-vowel formant analysis found no usable vowel segments.")
        return None

    f1_weighted, f2_weighted, f3_weighted = compute_weighted_formants(segments)
    summaries = summarize_by_vowel_class(segments)
    stabilities = [s.stability_score for s in segments]
    mean_stability = float(np.mean(stabilities)) if stabilities else None
    evidence = PerVowelEvidence(
        segment_count=len(segments),
        vowel_class_count=len(summaries),
        mean_stability=mean_stability,
        language_model=(
            "aligned_vowel_segments" if aligned_vowel_segments else "english_heuristic"
        ),
    )
    return PerVowelFormantAnalysis(
        aggregate=FormantAggregate(
            f1_median=f1_weighted,
            f2_median=f2_weighted,
            f3_median=f3_weighted,
        ),
        vowel_segments=segments,
        vowel_summaries=summaries,
        evidence=evidence,
        formant_ceiling_hz=analysis.formant_ceiling_hz,
    )
