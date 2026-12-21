"""The scalar settings a backup restore puts in: goal, classification display and analysis
defaults (``backup_restore.plan_restore``), and the ``UserConfig`` fields each one covers. The
browser build keeps the same table in ``web/app/storage/restore-settings.ts``."""

from __future__ import annotations

import logging
from collections.abc import Collection, Mapping
from dataclasses import asdict, replace
from typing import Any

from vocal_analyzer import config as config_file
from vocal_analyzer.config import UserConfig, load_config, save_config
from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.storage import restore_journal
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.storage.preferences import read_preferences_for_write
from vocal_analyzer.storage.restore_journal import RestoreJournal
from vocal_analyzer.web import preferences
from vocal_analyzer.web.preferences import Preferences, preferences_from_dict, save_preferences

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
    data: dict[str, object],
    store: JobStore,
    available: Collection[str] | None = None,
    current: Preferences | None = None,
) -> Preferences:
    """Backup links must identify the same take. Undo checks the surviving local sessions."""
    prefs = preferences_from_dict(data)
    references = dict(prefs.reference_recordings)
    for goal, session in prefs.reference_recordings.items():
        found = session in available if available is not None else store.has_saved_session(session)
        if found:
            continue
        previous = current.reference_recordings.get(goal) if current else None
        if previous and store.has_saved_session(previous):
            references[goal] = previous
        else:
            del references[goal]
    return replace(prefs, reference_recordings=references)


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


def preferences_for_write() -> tuple[Preferences, bool]:
    """Read under the preferences lock, propagating I/O errors before any rewrite."""
    data, malformed = read_preferences_for_write(preferences.get_preferences_path())
    return (Preferences() if data is None else preferences_from_dict(data)), malformed


def preference_changes(
    current: Preferences, offered: dict[str, Any], store: JobStore, available: Collection[str]
) -> tuple[Preferences, list[str]]:
    old = current.to_dict()
    merged = restored_preferences(
        {**old, **offered}, store, available if "reference_recordings" in offered else None, current
    )
    replaced = [
        f"preferences.{key}"
        for key, value in merged.to_dict().items()
        if key != "schema_version" and value != old[key]
    ]
    return merged, replaced


def put_back_settings(journal: RestoreJournal, store: JobStore) -> list[str]:
    """Keep and report settings edited since restore. Revert the others."""
    kept: list[str] = []
    current, malformed = preferences_for_write()
    current_prefs = current.to_dict()
    prefs = dict(current_prefs)
    current_config = load_config()
    config, values = current_config, asdict(current_config)
    for name in journal.replaced:
        kind, key = name.split(".", 1)
        if kind == "preferences":
            now = current_prefs.get(key)
            after, before = journal.preferences_after.get(key), journal.preferences_before.get(key)
        else:
            now = read_setting(key, values)
            after = read_setting(key, journal.config_after)
            before = read_setting(key, journal.config_before)
        if now == before:
            continue
        if now != after:
            kept.append(name)
        elif kind == "preferences":
            prefs[key] = before
        else:
            config = copy_setting(key, journal.config_before, config)
    restored = restored_preferences(prefs, store)
    if restored.to_dict() != current_prefs:
        save_preferences(restored, replace_unparseable=malformed)
    if not journal.config_stored and asdict(config) == journal.config_before:
        restore_journal.remove_restored_config(config_file.get_config_path())
    elif config != current_config:
        save_config(config)
    return kept
