"""What the header of a report says about its recording and goal."""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.models.profiles import VoiceGoalProfile, profile_for
from vocal_analyzer.models.results import AnalysisResult


def file_label(result: AnalysisResult) -> str:
    """Name the recording without its folder, which usually holds the account name.

    A saved report may be shared.
    """
    return Path(result.audio_info.file_path).name


def goal_label(result: AnalysisResult, profile: VoiceGoalProfile | None) -> str:
    """Name the goal, or "Personal tracking" when ``profile`` hides classification.

    The profile decides because some metrics keep a label that is not a
    reference band, such as pitch-tilt coherence, when classification is off.
    """
    if profile is None:
        profile = profile_for(result.goal_profile)
    if profile.classify_metrics or profile.key == "custom_tracking_only":
        return profile.display_name
    return "Personal tracking"
