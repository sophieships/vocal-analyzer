"""Resolve live display state for analysis and session result payloads."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from vocal_analyzer.engine.method_versions import method_version
from vocal_analyzer.models.profiles import (
    EXPRESSIVENESS_METRIC,
    PITCH_METRIC,
    RESONANCE_METRIC,
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    profile_from_snapshot,
    resolve_effective_profile,
    same_targets,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.models.session import SESSION_HEADLINE_KEYS
from vocal_analyzer.summaries.evidence_tiers import DISPLAY_METRIC_PATHS
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import (
    build_evidence_status,
    build_metric_displays,
    metric_display_to_dict,
)

FRONTEND_RANGES: dict[str, MetricRanges] = {
    "pitch": PITCH_RANGES,
    "formant_dispersion": FORMANT_DISPERSION_RANGES,
}

# How far a headline value moves when the same recording is re-encoded or
# resampled, keyed like the report's targets. A value within this distance of
# a target band edge is at the edge of the band. Derived and explained in
# docs/design/band-edge-tolerance.md. Resonance is held out until the formant
# ceiling search is stable across codecs (#726).
BAND_EDGE_TOLERANCES: dict[str, float] = {
    PITCH_METRIC: 2.0,
    EXPRESSIVENESS_METRIC: 0.2,
}

# How far outside a target band a value still reads "near" it, in semitones,
# on either side and keyed like the report's targets. Pitch and resonance edges
# scale by 2^(m/12); expressiveness is already in semitones, so its margin adds
# to the edge. Where a band-edge tolerance is published the margin is never less
# than twice it. Derived and explained in docs/design/near-margin.md.
NEAR_MARGINS_ST: dict[str, float] = {
    PITCH_METRIC: 1.0,
    RESONANCE_METRIC: 0.5,
    EXPRESSIVENESS_METRIC: 0.5,
}


def expressiveness_band(profile: VoiceGoalProfile) -> dict[str, float] | None:
    """Return the effective profile's expressiveness target band."""
    return target_band(profile, EXPRESSIVENESS_METRIC)


def target_band(profile: VoiceGoalProfile, metric_key: str) -> dict[str, float] | None:
    """Return the low/high target band for a metric."""
    band = profile.target_bands.get(metric_key)
    if band is None:
        return None
    return {"low": band.low, "high": band.high}


def serialize_range(rng: MetricRanges) -> dict[str, Any]:
    """Convert a metric range into the payload expected by the frontend."""
    return {
        "metric_name": rng.metric_name,
        "unit": rng.unit,
        "masculine": {"low": rng.masculine.low, "high": rng.masculine.high},
        "androgynous": {"low": rng.androgynous.low, "high": rng.androgynous.high},
        "feminine": {"low": rng.feminine.low, "high": rng.feminine.high},
    }


def headline_method_versions(version: str | dict[str, str] | None) -> dict[str, str]:
    """Resolve the stamped method version of each session headline metric."""
    return {
        key: method_version(version, DISPLAY_METRIC_PATHS[key][0]) for key in SESSION_HEADLINE_KEYS
    }


def present_metrics(result: AnalysisResult, profile: VoiceGoalProfile) -> dict[str, Any]:
    """Resolve display metrics and target bands from explicit profile preferences."""
    displays = build_metric_displays(result, goal_profile=profile)
    return {
        "metrics": [metric_display_to_dict(metric) for metric in displays],
        "evidence_status": build_evidence_status(displays),
        "method_versions": headline_method_versions(result.analysis_method_version),
        **present_targets(profile),
        "band_edge_tolerances": dict(BAND_EDGE_TOLERANCES),
    }


def present_summary(
    result: AnalysisResult,
    profile: VoiceGoalProfile,
    *,
    show_classification: bool,
) -> str:
    """Build prose using the display preference while retaining metric classifications."""
    return generate_summary(result, profile=profile, show_classification=show_classification)


def present_report(
    stored: dict[str, Any], *, profile: VoiceGoalProfile, show_classification: bool,
) -> dict[str, Any]:
    """Refresh a saved report's display from explicit current preferences."""
    result = AnalysisResult.from_dict(stored["analysis"])
    return {
        **stored,
        **present_metrics(result, profile),
        "summary": present_summary(result, profile, show_classification=show_classification),
    }


ProfileBasis = Literal["analysis", "current"]


def saved_report_profile(
    stored: Mapping[str, Any],
    *,
    basis: ProfileBasis,
    current_key: str,
    overrides: Mapping[str, BandOverride],
) -> tuple[VoiceGoalProfile, dict[str, Any]]:
    """Choose the profile a saved report is presented against (ADR 0007, point 4).

    Both runtimes call this with the current goal profile key and band overrides.
    The ``analysis`` basis is the resolved profile snapshot in the report's
    ``provenance.profile``, presented exactly as stored. A report saved before
    reports carried that block falls back to its analysed goal profile with the
    current overrides. The ``current`` basis is the current goal profile with the
    current overrides. Also returns the report's ``presented_profile`` field,
    which says whether the chosen profile differs from the current one.
    """
    current = resolve_effective_profile(
        get_profile(current_key), overrides, show_classification=True
    )
    profile = current
    if basis == "analysis":
        provenance = stored.get("provenance")
        snapshot = provenance.get("profile") if isinstance(provenance, Mapping) else None
        recorded = profile_from_snapshot(snapshot) if isinstance(snapshot, Mapping) else None
        profile = recorded or resolve_effective_profile(
            get_profile(AnalysisResult.from_dict(dict(stored["analysis"])).goal_profile),
            overrides,
            show_classification=True,
        )
    return profile, {
        "key": profile.key,
        "display_name": profile.display_name,
        "basis": basis,
        "matches_current": same_targets(profile, current),
        "current_key": current.key,
        "current_display_name": current.display_name,
    }


def present_targets(profile: VoiceGoalProfile) -> dict[str, Any]:
    """Resolve target bands, directions and near margins for an explicit effective profile."""
    return {
        "targets": {
            "pitch": target_band(profile, PITCH_METRIC),
            "resonance": target_band(profile, RESONANCE_METRIC),
            "expressiveness": expressiveness_band(profile),
        },
        "target_directions": dict(profile.target_directions),
        "near_margins": dict(NEAR_MARGINS_ST),
    }
