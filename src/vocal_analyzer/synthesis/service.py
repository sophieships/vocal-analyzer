"""One sketch operation for the server route and the browser worker."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from vocal_analyzer.models.profiles import PITCH_METRIC, RESONANCE_METRIC, VoiceGoalProfile
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.presentation import target_band

from .render import match_tilt, render_sketch
from .sketch import SketchParams, SketchUnavailable, sketch_from_result, sketch_from_targets


def synthesize_sketch(
    kind: Literal["take", "target"],
    *,
    report: Mapping[str, Any] | None,
    profile: VoiceGoalProfile,
    vowel: str | None,
    duration_s: float,
) -> tuple[SketchParams, bytes]:
    """Map a saved report (take) or the profile's target bands (target) and render PCM16 WAV.

    `report` is the saved session result whose `analysis` holds the `AnalysisResult` dictionary.
    Raises `SketchUnavailable` when the report or bands cannot be sketched and
    `SynthesisUnavailable` when klattwerk is not installed.
    """
    if kind == "take":
        if not isinstance(report, Mapping) or not isinstance(report.get("analysis"), dict):
            raise SketchUnavailable("Saved session has no analysis dictionary")
        try:
            result = AnalysisResult.from_dict(report["analysis"])
        except (KeyError, TypeError, AttributeError, ValueError, OverflowError) as exc:
            raise SketchUnavailable(f"Saved analysis cannot be decoded: {exc}") from exc
        params = sketch_from_result(result, duration_s=duration_s)
    else:
        params = sketch_from_targets(
            target_band(profile, PITCH_METRIC),
            target_band(profile, RESONANCE_METRIC),
            vowel=vowel,
            duration_s=duration_s,
        )
    params = match_tilt(params)
    return params, render_sketch(params)
