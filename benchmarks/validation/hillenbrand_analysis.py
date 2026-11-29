"""Score the saved formant estimator on individual natural vowel tokens."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from statistics import median

import numpy as np
import parselmouth

from benchmarks.validation import arctic_egg_derive
from benchmarks.validation.hillenbrand import Readings, Token
from vocal_analyzer.benchmark_reader.tolerances import METRIC_TOLERANCES
from vocal_analyzer.engine.analyzer import AnalysisConfig
from vocal_analyzer.engine.audio import preprocess_audio
from vocal_analyzer.engine.formant_analysis import (
    PreparedFormantAnalysis,
    is_formant_within_ceiling,
    prepare_formant_analysis,
)
from vocal_analyzer.engine.formants import (
    extract_per_vowel_formants,
    extract_whole_recording_formants,
)
from vocal_analyzer.engine.pitch import VoicedFrameInfo, extract_pitch
from vocal_analyzer.engine.vowel_segments import _voicing_lookup
from vocal_analyzer.models.timeline import AlignedVowelSegment

CONFIG = AnalysisConfig(formant_mode="both")
TOLERANCES = tuple(METRIC_TOLERANCES[f"formants.f{i}_median"] for i in range(1, 5))


@dataclass(frozen=True)
class Comparison:
    reference_hz: Readings
    estimate_hz: Readings


@dataclass(frozen=True)
class TokenResult:
    token_id: str
    group: str
    vowel: str
    f0_bin: str
    duration_s: float
    comparisons: dict[str, Comparison]
    ceiling_hz: float | None
    heuristic_ceiling_hz: float | None
    ceiling_search_ran: bool
    reduced_order_search_ran: bool
    f4_refit_adopted: bool
    f5_hz: float | None
    f4_bandwidth_hz: float | None
    broad_pole_in_window: bool | None
    judge_difference_ms: float
    judge_marks_outside_nucleus: int


def f0_bin(f0_hz: float | None) -> str:
    if f0_hz is None:
        return "missing"
    if f0_hz < 180:
        return "<180 Hz"
    if f0_hz < 220:
        return "180-<220 Hz"
    if f0_hz <= 260:
        return "220-260 Hz"
    return ">260 Hz"


def _read_wav(token: Token) -> parselmouth.Sound:
    samples, rate = arctic_egg_derive.read_wav(token.wav)
    if samples.shape[0] != 1 or rate != 16_000:
        raise ValueError(f"Unexpected WAV format for {token.token_id}")
    return parselmouth.Sound(samples, sampling_frequency=rate)


def _at(analysis: PreparedFormantAnalysis, index: int, time_s: float) -> float | None:
    value = analysis.formant_for(index).get_value_at_time(index, time_s)
    return value if is_formant_within_ceiling(value, analysis.formant_ceiling_hz) else None


def _median(values: Iterable[float | None]) -> float | None:
    measured = [value for value in values if value is not None and isfinite(value) and value > 0]
    return median(measured) if measured else None


def _saved(analysis: PreparedFormantAnalysis, voiced: VoicedFrameInfo) -> Readings:
    result = extract_whole_recording_formants(voiced, analysis=analysis)
    return (
        result.f1_median or None,
        result.f2_median or None,
        result.f3_median or None,
        result.f4_median,
    )


def _steady_window(
    token: Token,
    sound: parselmouth.Sound,
    voiced: VoicedFrameInfo,
    analysis: PreparedFormantAnalysis,
) -> Readings:
    start, end = token.timing.steady_window_s()
    per_vowel = extract_per_vowel_formants(
        sound,
        voiced,
        analysis=analysis,
        aligned_vowel_segments=[AlignedVowelSegment(token.vowel, start, end)],
    )
    is_voiced = _voicing_lookup(voiced)
    # The product per-vowel result carries F1-F3. F4 here is a track diagnostic.
    f4 = _median(_at(analysis, 4, time) for time in np.arange(start, end, 0.005) if is_voiced(time))
    vowel = per_vowel.vowel_segments[0] if per_vowel else None
    return (vowel.f1, vowel.f2, vowel.f3, f4) if vowel else (None, None, None, f4)


def _broad_pole_in_window(
    token: Token, analysis: PreparedFormantAnalysis, voiced: VoicedFrameInfo
) -> bool | None:
    """Return whether the four conditions coincide at a voiced time in the judge window."""
    f3_ref, f4_ref = token.coarse.steady_hz[2:]
    if f3_ref is None or f4_ref is None:
        return None
    tol_f3, tol_f4 = TOLERANCES[2].allowed_delta(f3_ref), TOLERANCES[3].allowed_delta(f4_ref)
    start, end = token.timing.steady_window_s()
    match = None
    for time in voiced.voiced_times:
        if not start <= time < end:
            continue
        f3, f4, f5 = (_at(analysis, index, time) for index in (3, 4, 5))
        b4 = analysis.formant_for(4).get_bandwidth_at_time(4, time)
        if f3 is None or f4 is None or f5 is None or not isfinite(b4) or b4 <= 0:
            continue
        match = (
            b4 >= 900
            and abs(f3 - f3_ref) <= tol_f3
            and f4_ref - f4 > tol_f4
            and abs(f5 - f4_ref) <= tol_f4
        )
        if match:
            break
    return match


def score_token(token: Token) -> TokenResult:
    # Corpus clips are too short for the app's recording intake. Use its acoustic stages
    # directly so that the original samples, pitch timestamps and vowel timing stay intact.
    sound = preprocess_audio(_read_wav(token))
    pitch, voiced = extract_pitch(
        sound,
        pitch_floor=CONFIG.pitch_floor,
        pitch_ceiling=CONFIG.pitch_ceiling,
        adaptive=CONFIG.adaptive_pitch,
    )
    analysis = heuristic = None
    saved = steady = fixed = (None,) * 4
    f5 = b4 = broad_pole = None
    if len(voiced.voiced_times):
        analysis = prepare_formant_analysis(
            sound,
            pitch_median_hz=pitch.median,
            optimize_ceiling=CONFIG.optimize_formant_ceiling,
            voiced_times=voiced.voiced_times,
        )
        heuristic = prepare_formant_analysis(sound, pitch_median_hz=pitch.median)
        saved = _saved(analysis, voiced)
        steady = _steady_window(token, sound, voiced, analysis)
        fixed = _saved(heuristic, voiced)
        f5 = _median(_at(analysis, 5, time) for time in voiced.voiced_times)
        b4 = _median(
            analysis.formant_for(4).get_bandwidth_at_time(4, time)
            for time in voiced.voiced_times
            if _at(analysis, 4, time) is not None
        )
        broad_pole = _broad_pole_in_window(token, analysis, voiced)
    reference = token.coarse.steady_hz
    comparisons = {
        "saved": Comparison(reference, saved),
        "judge window": Comparison(reference, steady),
        "saved, heuristic ceiling": Comparison(reference, fixed),
    }
    for percent, expected in token.coarse.contour_hz.items():
        time = token.timing.at_percent_s(percent)
        observed = tuple(_at(analysis, i, time) for i in range(1, 4)) if analysis else (None,) * 3
        comparisons[f"{percent}% point"] = Comparison(expected, observed)
    timing = token.timing
    marks = (timing.judge_1_ms, timing.judge_2_ms)
    return TokenResult(
        token.token_id,
        token.group,
        token.vowel,
        f0_bin(token.coarse.f0_hz),
        sound.duration,
        comparisons,
        analysis.formant_ceiling_hz if analysis else None,
        heuristic.formant_ceiling_hz if heuristic else None,
        bool(analysis and analysis.ceiling_search_ran),
        bool(analysis and analysis.reduced_order_search_ran),
        bool(analysis and analysis.f4_refit_adopted),
        f5,
        b4,
        broad_pole,
        abs(marks[0] - marks[1]),
        sum(not timing.onset_ms <= mark <= timing.offset_ms for mark in marks),
    )
