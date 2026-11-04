"""The scalar settings a backup restore puts in: goal, classification display and analysis
defaults (``backup_restore.plan_restore``)."""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from vocal_analyzer.config import UserConfig
from vocal_analyzer.models.profiles import BUILTIN_PROFILES

logger = logging.getLogger(__name__)


def restored_config(current: UserConfig, value: object) -> tuple[UserConfig, list[str]]:
    """The scalar settings with the backup's values put in where this build accepts them."""
    if not isinstance(value, dict):
        return current, []
    config, changed = current, []

    def attempt(name: str, **fields: Any) -> None:
        nonlocal config
        try:
            candidate = replace(config, **fields)
        except (TypeError, ValueError):
            logger.info("Backup restore keeps %s: this build does not accept %r.", name, fields)
            return
        if candidate != config:
            config = candidate
            changed.append(name)

    profile = value.get("goal_profile")
    if value.get("goal_profile_chosen") is True and profile in BUILTIN_PROFILES:
        origin = value.get("goal_profile_origin")
        attempt(
            "goal_profile",
            goal_profile=profile,
            goal_profile_chosen=True,
            goal_profile_origin=origin,
        )
    if isinstance(value.get("show_classification"), bool):
        attempt("show_classification", show_classification=value["show_classification"])
    analysis = value.get("analysis_settings")
    if isinstance(analysis, dict):
        floor, ceiling = analysis.get("pitch_floor"), analysis.get("pitch_ceiling")
        if isinstance(floor, int | float) and isinstance(ceiling, int | float):
            attempt("pitch_range", pitch_floor=float(floor), pitch_ceiling=float(ceiling))
        for name in ("formant_mode", "sibilant_method"):
            if isinstance(analysis.get(name), str):
                attempt(name, **{name: analysis[name]})
    return config, changed
