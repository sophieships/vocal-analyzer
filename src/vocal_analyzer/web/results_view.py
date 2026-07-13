"""Resolve live display state for analysis and session result payloads."""

from __future__ import annotations

import logging
from typing import Any, Final

from vocal_analyzer.cli.config import load_config
from vocal_analyzer.models.profiles import (
    PITCH_METRIC,
    RESONANCE_METRIC,
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status,
    build_metric_displays,
    metric_display_to_dict,
)
from vocal_analyzer.web.preferences import load_preferences

logger = logging.getLogger(__name__)

FRONTEND_RANGES: dict[str, MetricRanges] = {
    "pitch": PITCH_RANGES,
    "formant_dispersion": FORMANT_DISPERSION_RANGES,
}
EXPRESSIVENESS_METRIC: Final = "expressiveness"
_EXPRESSIVENESS_DEFAULT_BAND: Final[dict[str, float]] = {"low": 3.0, "high": 6.0}


def _expressiveness_band(profile: VoiceGoalProfile) -> dict[str, float] | None:
    """Return the expressiveness band surfaces should draw."""
    if not profile.target_labels:
        return None
    override = load_preferences().target_overrides.get(EXPRESSIVENESS_METRIC)
    low = override.low if override and override.low is not None else None
    high = override.high if override and override.high is not None else None
    if low is None:
        low = _EXPRESSIVENESS_DEFAULT_BAND["low"]
    if high is None:
        high = _EXPRESSIVENESS_DEFAULT_BAND["high"]
    if not low < high:
        return dict(_EXPRESSIVENESS_DEFAULT_BAND)
    return {"low": low, "high": high}


def _preference_overrides() -> dict[str, BandOverride]:
    """Build the resolution-layer overrides from saved web preferences."""
    return {
        metric: BandOverride(low=override.low, high=override.high)
        for metric, override in load_preferences().target_overrides.items()
    }


def _effective_profile_for_result(result: AnalysisResult) -> VoiceGoalProfile:
    """Resolve the effective goal profile used to render a result."""
    return resolve_effective_profile(
        get_profile(result.goal_profile),
        _preference_overrides(),
        show_classification=True,
    )


def _current_effective_profile() -> VoiceGoalProfile:
    """Resolve the effective profile for surfaces with no single result."""
    config = load_config()
    return resolve_effective_profile(
        get_profile(config.goal_profile),
        _preference_overrides(),
        show_classification=config.show_classification,
    )


def _target_band(profile: VoiceGoalProfile, metric_key: str) -> dict[str, float] | None:
    """Return the low/high target band for a metric."""
    ranges = profile.metric_targets.get(metric_key)
    label = profile.target_labels.get(metric_key)
    if ranges is None or label is None:
        return None
    band = getattr(ranges, label, None)
    if band is None:
        return None
    return {"low": band.low, "high": band.high}


def _serialize_range(rng: MetricRanges) -> dict[str, Any]:
    """Convert a metric range into the payload expected by the frontend."""
    return {
        "metric_name": rng.metric_name,
        "unit": rng.unit,
        "masculine": {"low": rng.masculine.low, "high": rng.masculine.high},
        "androgynous": {"low": rng.androgynous.low, "high": rng.androgynous.high},
        "feminine": {"low": rng.feminine.low, "high": rng.feminine.high},
    }


def _result_with_live_metrics(
    stored: dict[str, Any] | None, session_id: str
) -> dict[str, Any] | None:
    """Re-derive stored metric displays through the profile resolved now."""
    if not isinstance(stored, dict):
        return stored
    analysis_payload = stored.get("analysis")
    if not isinstance(analysis_payload, dict):
        return stored
    try:
        result = AnalysisResult.from_dict(analysis_payload)
        effective_profile = _effective_profile_for_result(result)
        metric_displays = build_metric_displays(result, goal_profile=effective_profile)
        refreshed = dict(stored)
        refreshed["metrics"] = [metric_display_to_dict(m) for m in metric_displays]
        refreshed["evidence_status"] = build_evidence_status(metric_displays)
        refreshed["targets"] = {
            "pitch": _target_band(effective_profile, PITCH_METRIC),
            "resonance": _target_band(effective_profile, RESONANCE_METRIC),
            "expressiveness": _expressiveness_band(effective_profile),
        }
    except Exception:
        # Deliberate stale fallback: the display degrades to the frozen
        # at-analysis-time payload rather than a 500. ERROR, not warning — a
        # systematic rebuild failure means every read of this session serves
        # data the current preferences no longer describe.
        logger.error(
            "Serving session %s's stored metric displays/targets: the stored "
            "analysis would not rebuild through the live profile.",
            session_id,
            exc_info=True,
        )
        return stored
    try:
        # The stored summary paragraph bakes the analysis-time classification
        # language; rebuild it through the same live profile as the metrics so
        # a target-band override that reclassifies a value (feminine -> below
        # band, say) can't leave the summary asserting the stale class the
        # metrics no longer carry (#346, extends the #344 read-time funnel).
        # Its own try: prose is decoration next to the metrics, so a summary
        # defect must not discard the successfully rebuilt metrics/targets —
        # only the summary falls back to the stored paragraph.
        refreshed["summary"] = generate_summary(result, profile=effective_profile)
    except Exception:
        logger.warning(
            "Serving session %s's stored summary: the live-profile summary "
            "rebuild failed (metrics/targets were still rebuilt).",
            session_id,
            exc_info=True,
        )
    return refreshed
