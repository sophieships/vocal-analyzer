"""Resolve live display state for analysis and session result payloads."""

from __future__ import annotations

import logging
from typing import Any

from vocal_analyzer.config import load_config
from vocal_analyzer.models.profiles import (
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries import presentation
from vocal_analyzer.web.preferences import load_preferences

logger = logging.getLogger(__name__)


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


def _current_effective_profile(*, show_classification: bool | None = None) -> VoiceGoalProfile:
    """Resolve the current goal profile with the current band overrides.

    ``show_classification`` defaults to the config value. A web payload passes
    True, because web payloads always carry the classification and the browser
    applies the display preference.
    """
    config = load_config()
    return resolve_effective_profile(
        get_profile(config.goal_profile),
        _preference_overrides(),
        show_classification=(
            config.show_classification if show_classification is None else show_classification
        ),
    )


def _result_with_live_metrics(
    stored: dict[str, Any] | None,
    session_id: str,
    *,
    basis: presentation.ProfileBasis = "analysis",
) -> dict[str, Any] | None:
    """Re-derive stored metric displays through the profile the basis selects.

    ``analysis`` presents the report against the profile it was analysed with,
    ``current`` against the current goal profile (ADR 0007, point 4).
    """
    if not isinstance(stored, dict):
        return stored
    analysis_payload = stored.get("analysis")
    if not isinstance(analysis_payload, dict):
        return stored
    try:
        result = AnalysisResult.from_dict(analysis_payload)
        effective_profile, presented = presentation.saved_report_profile(
            stored,
            basis=basis,
            analysed=_effective_profile_for_result(result),
            current=_current_effective_profile(show_classification=True),
        )
        refreshed = dict(stored)
        refreshed.update(presentation.present_metrics(result, effective_profile))
        refreshed["presented_profile"] = presented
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
        # Method versions come from the stamp alone, so even a report stored
        # before they were resolved carries them for Compare.
        return {
            **stored,
            "method_versions": presentation.headline_method_versions(
                analysis_payload.get("analysis_method_version")
            ),
        }
    try:
        # Rebuild prose with the current display policy while preserving reference classes.
        refreshed["summary"] = presentation.present_summary(
            result, effective_profile, show_classification=load_config().show_classification
        )
    except Exception:
        logger.warning(
            "Serving session %s's stored summary: the live-profile summary "
            "rebuild failed (metrics/targets were still rebuilt).",
            session_id,
            exc_info=True,
        )
    return refreshed
