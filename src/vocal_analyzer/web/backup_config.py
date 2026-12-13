"""The scalar settings a backup restore puts in: goal, classification display and analysis
defaults (``backup_restore.plan_restore``), and the ``UserConfig`` fields each one covers. The
browser build keeps the same table in ``web/app/storage/restore-settings.ts``."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import replace
from typing import Any

from vocal_analyzer.config import UserConfig
from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web.preferences import Preferences, preferences_from_dict

logger = logging.getLogger(__name__)

#: The ``UserConfig`` fields of each setting a restore names as ``settings.<name>``.
SETTING_FIELDS: dict[str, tuple[str, ...]] = {
    "goal_profile": ("goal_profile", "goal_profile_chosen", "goal_profile_origin", "goal_set_at"),
    "show_classification": ("show_classification",),
    "pitch_range": ("pitch_floor", "pitch_ceiling"),
    "formant_mode": ("formant_mode",),
    "sibilant_method": ("sibilant_method",),
}


def restored_preferences(
    data: dict[str, object], store: JobStore, available: Collection[str] | None = None
) -> Preferences:
    """Backup links must identify the same take. Undo checks the surviving local sessions."""
    prefs = preferences_from_dict(data)
    return replace(
        prefs,
        reference_recordings={
            goal: session
            for goal, session in prefs.reference_recordings.items()
            if (session in available if available is not None else store.has_saved_session(session))
        },
    )


def read_setting(name: str, config: Mapping[str, Any]) -> list[Any]:
    """The values of setting ``name`` in ``config``, a ``UserConfig`` as a dict."""
    return [config.get(key) for key in SETTING_FIELDS[name]]


def copy_setting(name: str, source: Mapping[str, Any], to: UserConfig) -> UserConfig:
    """``to`` with setting ``name`` taken from ``source``; raises ``ValueError`` or
    ``TypeError`` for a value ``UserConfig`` refuses."""
    fields: dict[str, Any] = {key: source.get(key) for key in SETTING_FIELDS[name]}
    return replace(to, **fields)


def restored_config(current: UserConfig, value: object) -> tuple[UserConfig, list[str]]:
    """The scalar settings with the backup's values put in where this build accepts them."""
    if not isinstance(value, dict):
        return current, []
    config, changed = current, []

    def attempt(name: str, *values: Any) -> None:
        nonlocal config
        source = dict(zip(SETTING_FIELDS[name], values, strict=True))
        try:
            candidate = copy_setting(name, source, config)
        except (TypeError, ValueError):
            logger.info("Backup restore keeps %s: this build does not accept %r.", name, source)
            return
        if candidate != config:
            config = candidate
            changed.append(name)

    profile = value.get("goal_profile")
    if value.get("goal_profile_chosen") is True and profile in builtin_goal_profiles():
        started = value.get("goal_set_at")
        if started is None and profile == current.goal_profile:
            started = current.goal_set_at
        attempt(
            "goal_profile",
            profile,
            True,
            value.get("goal_profile_origin"),
            started,
        )
    if isinstance(value.get("show_classification"), bool):
        attempt("show_classification", value["show_classification"])
    analysis = value.get("analysis_settings")
    if isinstance(analysis, dict):
        floor, ceiling = analysis.get("pitch_floor"), analysis.get("pitch_ceiling")
        if isinstance(floor, int | float) and isinstance(ceiling, int | float):
            attempt("pitch_range", float(floor), float(ceiling))
        for name in ("formant_mode", "sibilant_method"):
            if isinstance(analysis.get(name), str):
                attempt(name, analysis[name])
    return config, changed
