"""Which goal profile a person who never chose one starts on, decided once."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from vocal_analyzer import config as config_file
from vocal_analyzer.config import UserConfig, load_config, save_config
from vocal_analyzer.models.profiles import LEGACY_RESULT_PROFILE_KEY
from vocal_analyzer.storage.atomic import locked_file


def settle_unchosen_goal_profile(
    has_saved_sessions: Callable[[], bool], path: Path | None = None
) -> UserConfig:
    """Decide, once, which profile a person who never chose a goal starts on.

    Before tracking only was the default for an unchosen goal, the feminine
    reference was. Someone who already has saved sessions has been seeing
    feminine bands, so feminine is written for them, marked ``legacy_default``
    so Home asks them to keep it or choose. Someone with none starts on tracking
    only. The recorded origin makes this run once: a later call, after the new
    user's first upload, leaves their config alone. Call it at startup, before
    any upload, never from ``load_config``.
    """
    config_path = path or config_file.get_config_path()
    with locked_file(config_path):
        current = load_config(config_path)
        if current.goal_profile_chosen and current.goal_set_at is None:
            settled = replace(current, goal_set_at=time.time())
        elif current.goal_profile_chosen or current.goal_profile_origin is not None:
            return current
        elif has_saved_sessions():
            settled = replace(
                current,
                goal_profile=LEGACY_RESULT_PROFILE_KEY,
                goal_profile_chosen=True,
                goal_set_at=time.time(),
                goal_profile_origin="legacy_default",
            )
        else:
            settled = replace(current, goal_profile_origin="tracking_default")
        save_config(settled, config_path)
        return settled
