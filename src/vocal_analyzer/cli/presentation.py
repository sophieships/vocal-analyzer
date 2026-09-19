"""Resolve CLI presentation using the shared scalar and structured preferences."""

from vocal_analyzer.cli.config import UserConfig, load_config
from vocal_analyzer.models.profiles import (
    BandOverride,
    VoiceGoalProfile,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.web.preferences import load_preferences


def load_presentation_profile(
    key: str | None = None, *, config: UserConfig | None = None
) -> VoiceGoalProfile:
    config = config if config is not None else load_config()
    overrides = {
        metric: BandOverride(low=band.low, high=band.high)
        for metric, band in load_preferences().target_overrides.items()
    }
    return resolve_effective_profile(
        get_profile(key or config.goal_profile),
        overrides,
        show_classification=config.show_classification,
    )
