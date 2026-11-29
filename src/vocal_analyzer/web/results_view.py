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
from vocal_analyzer.storage.saved_report import read_report
from vocal_analyzer.summaries import presentation
from vocal_analyzer.summaries.timeline_resonance import present_f1_f3_resonance
from vocal_analyzer.web.preferences import load_preferences

logger = logging.getLogger(__name__)


def _preference_overrides() -> dict[str, BandOverride]:
    """Build the resolution-layer overrides from saved web preferences."""
    return {
        metric: BandOverride(low=override.low, high=override.high)
        for metric, override in load_preferences().target_overrides.items()
    }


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
    stored: dict[str, Any] | None, session_id: str
) -> dict[str, Any] | None:
    """Re-derive stored metric displays through the current goal profile and bands (ADR 0010)."""
    if not isinstance(stored, dict):
        return stored
    resonance = present_f1_f3_resonance(stored)
    try:
        refreshed, result = read_report(stored)
        if result is None:
            return stored
        refreshed.update(resonance)
        effective_profile = _current_effective_profile(show_classification=True)
        refreshed.update(presentation.present_metrics(result, effective_profile))
        refreshed["presented_profile"] = presentation.presented_profile(effective_profile)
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
            **resonance,
            "method_versions": presentation.headline_method_versions(
                stored["analysis"].get("analysis_method_version")
            ),
        }
    try:
        # Rebuild prose with the current display policy while preserving reference classes.
        refreshed["summary"] = presentation.present_summary(
            result, effective_profile, show_classification=load_config().show_classification
        )
    except Exception:  # noqa: BLE001 - keep the saved summary if regeneration fails
        logger.warning(
            "Serving session %s's stored summary: the live-profile summary "
            "rebuild failed (metrics/targets were still rebuilt).",
            session_id,
            exc_info=True,
        )
    return refreshed
