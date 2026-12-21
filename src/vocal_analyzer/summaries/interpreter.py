"""Plain-English summary of analysis results.

:func:`generate_summary` is the only public entry point: a short data-only
paragraph synthesizing pitch, resonance, and voice-quality findings. The
registry carries no coaching language and neither does this module.

Numeric metric values still flow through
:func:`vocal_analyzer.summaries.metric_registry.build_metric_displays`,
which is the canonical source of truth for the dashboard, HTML report,
and Markdown report.
"""

from __future__ import annotations

from vocal_analyzer.models.profiles import VoiceGoalProfile, profile_for
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.display_core import display_result


def generate_summary(
    result: AnalysisResult,
    profile: VoiceGoalProfile | None = None,
    *,
    show_classification: bool = True,
) -> str:
    """Generate a brief data-only summary paragraph for an analysis result.

    The summary respects ``result.goal_profile``. A profile with no metrics
    in ``classify_metrics`` (e.g. ``custom_tracking_only``) emits a value-
    only lead paragraph and skips reference-range language. Reference
    profiles use their selected band data — today, all reference profiles
    share band values, so only labels and target differ.

    ``profile`` supplies the same resolved presentation policy as the registry.
    Personal target edits never reshape the immutable reference classifications.
    ``show_classification`` gates prose independently for web payloads that retain
    classifications for client-side display preferences.
    """
    if profile is None:
        profile = profile_for(result.goal_profile)
    summary: str = display_result(
        result, profile, "summary", show_classification=show_classification
    )
    return summary
