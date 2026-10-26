"""Adaptive exercise target derivation from the user's own history."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from statistics import median
from typing import Final, Literal, TypeAlias

from vocal_analyzer.models.results import AnalysisResult

DEFAULT_PITCH_ANCHOR_HZ: Final[float] = 180.0
DEFAULT_RESONANCE_ANCHOR_HZ: Final[float] = 1100.0
MIN_PITCH_TARGET_HZ: Final[float] = 60.0
MAX_PITCH_TARGET_HZ: Final[float] = 700.0
MIN_PITCH_SPAN_HZ: Final[float] = 24.0


PitchAnchorSource: TypeAlias = Literal["default", "history", "saved", "assessment"]


@dataclass(frozen=True)
class ExerciseTargetProfile:
    """User-specific anchors used to materialize exercise definitions."""

    pitch_anchor_hz: float
    pitch_low_hz: float
    pitch_high_hz: float
    resonance_anchor_hz: float
    history_count: int
    pitch_anchor_source: PitchAnchorSource = "default"

    def to_dict(self) -> dict[str, float | int | str]:
        return {
            "pitch_anchor_hz": self.pitch_anchor_hz,
            "pitch_low_hz": self.pitch_low_hz,
            "pitch_high_hz": self.pitch_high_hz,
            "resonance_anchor_hz": self.resonance_anchor_hz,
            "history_count": self.history_count,
            "pitch_anchor_source": self.pitch_anchor_source,
        }


def derive_exercise_target_profile(
    results: Iterable[AnalysisResult],
    *,
    saved_pitch_anchor_hz: float | None = None,
) -> ExerciseTargetProfile:
    """Derive exercise anchors from saved user results, never gender thresholds.

    ``saved_pitch_anchor_hz`` (``target_overrides.pitch.anchor``) replaces the
    history or default anchor, read within 60-700 Hz. The history span moves
    with it by the ratio of the two anchors, so a step shifts the span instead
    of stretching it; without history the span is the anchor +/- 20 Hz.
    """
    result_list = list(results)
    pitch_medians = [result.pitch.median for result in result_list if result.pitch.median > 0]
    pitch_lows = [result.pitch.min for result in result_list if result.pitch.min > 0]
    pitch_highs = [result.pitch.max for result in result_list if result.pitch.max > 0]
    dispersions = [
        whole.formant_dispersion_hz
        for result in result_list
        if (whole := result.formants.whole_recording) is not None
        and whole.formant_dispersion_hz is not None
    ]

    history_anchor = float(median(pitch_medians)) if pitch_medians else None
    source: PitchAnchorSource = "history" if history_anchor is not None else "default"
    raw_anchor = history_anchor if history_anchor is not None else DEFAULT_PITCH_ANCHOR_HZ
    if saved_pitch_anchor_hz is not None:
        raw_anchor, source = saved_pitch_anchor_hz, "saved"
    anchor = _clamp(raw_anchor, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ)
    scale = anchor / _clamp(history_anchor, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ) if (
        source == "saved" and history_anchor is not None
    ) else 1.0
    observed_low = float(median(pitch_lows)) * scale if pitch_lows else anchor - 20.0
    observed_high = float(median(pitch_highs)) * scale if pitch_highs else anchor + 20.0
    observed_low, observed_high = sorted((observed_low, observed_high))
    observed_low = min(observed_low, anchor)
    observed_high = max(observed_high, anchor)
    observed_low = _clamp(observed_low, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ)
    observed_high = _clamp(observed_high, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ)
    if observed_high - observed_low < MIN_PITCH_SPAN_HZ:
        observed_low = anchor - 12.0
        observed_high = anchor + 12.0
        if observed_low < MIN_PITCH_TARGET_HZ:
            observed_high += MIN_PITCH_TARGET_HZ - observed_low
            observed_low = MIN_PITCH_TARGET_HZ
        if observed_high > MAX_PITCH_TARGET_HZ:
            observed_low -= observed_high - MAX_PITCH_TARGET_HZ
            observed_high = MAX_PITCH_TARGET_HZ
        observed_low = _clamp(observed_low, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ)
        observed_high = _clamp(observed_high, MIN_PITCH_TARGET_HZ, MAX_PITCH_TARGET_HZ)
    resonance_anchor = float(median(dispersions)) if dispersions else DEFAULT_RESONANCE_ANCHOR_HZ
    return ExerciseTargetProfile(
        pitch_anchor_hz=round(anchor, 2),
        pitch_low_hz=round(max(60.0, observed_low), 2),
        pitch_high_hz=round(min(700.0, observed_high), 2),
        resonance_anchor_hz=round(max(300.0, resonance_anchor), 2),
        history_count=len(result_list),
        pitch_anchor_source=source,
    )


def _clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))
