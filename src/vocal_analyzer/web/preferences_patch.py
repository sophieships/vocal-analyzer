"""Applying a preferences patch: merge it into the stored preferences and persist."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.storage.atomic import locked_file, move_aside_unparseable, read_json_for_rewrite
from vocal_analyzer.storage.jobs import JobStore
from vocal_analyzer.web import preferences
from vocal_analyzer.web.analysis_workers import analysis_resources
from vocal_analyzer.web.layout_types import LayoutBlock
from vocal_analyzer.web.preferences import (
    SCHEMA_VERSION,
    DisplayPrefs,
    Preferences,
    PreferencesConflictError,
    ReadingPassage,
    SurfaceDisplayPrefs,
    TargetOverride,
    preferences_etag,
    preferences_from_dict,
    save_preferences,
)

logger = logging.getLogger(__name__)


SurfaceDisplayPatch = Mapping[str, SurfaceDisplayPrefs | Mapping[str, str | int | bool] | None]
SURFACE_DISPLAY_FIELDS = frozenset({"feedback_mode", "chant_level", "tour_seen"})
_DISPLAY_FIELDS = frozenset({"resonance_unit", "default_timeline_zoom"})


def apply_patch(
    current: Preferences,
    *,
    target_overrides: Mapping[str, TargetOverride | None] | None = None,
    layout: Mapping[str, tuple[LayoutBlock, ...]] | None = None,
    reading_passage: ReadingPassage | None = None,
    reference_recordings: Mapping[str, str | None] | None = None,
    display: DisplayPrefs | Mapping[str, str] | None = None,
    surface_display: SurfaceDisplayPatch | None = None,
) -> Preferences:
    """Return ``current`` with the provided fields merged in (pure function).

    - ``target_overrides``: per-metric merge — a metric mapped to ``None``
      clears that override; any other value sets/replaces it.
    - ``layout``: per-surface replace — a provided surface replaces its blocks.
    - ``display``: per-field merge when passed as a mapping; a full
      ``DisplayPrefs`` replaces the entry wholesale.
    - ``surface_display``: per-surface, per-FIELD merge — a surface mapped to
      ``None`` clears its whole entry; a plain mapping sets only the fields it
      names and keeps the surface's other stored fields (so a chant-level
      patch can never silently reset a saved feedback mode, or vice versa); a
      full ``SurfaceDisplayPrefs`` replaces the entry wholesale.

    Omitted arguments leave that section untouched, so a PATCH only needs to
    send what changed.
    """
    new_overrides = dict(current.target_overrides)
    if target_overrides is not None:
        for metric, override in target_overrides.items():
            if override is None:
                new_overrides.pop(metric, None)
            else:
                new_overrides[metric] = override

    references = dict(current.reference_recordings)
    for goal, recording in (reference_recordings or {}).items():
        if goal not in builtin_goal_profiles():
            raise ValueError(f"Unknown goal profile: {goal}.")
        if recording is None:
            references.pop(goal, None)
        else:
            references[goal] = recording

    new_layout = dict(current.layout)
    if layout is not None:
        for surface, blocks in layout.items():
            new_layout[surface] = tuple(blocks)

    new_display = current.display
    if display is not None:
        if isinstance(display, DisplayPrefs):
            new_display = display
        else:
            unknown = set(display) - _DISPLAY_FIELDS
            if unknown:
                raise ValueError(f"Unknown display field(s): {', '.join(sorted(unknown))}.")
            # The patch values are unchecked strings; __post_init__ validates them.
            fields: dict[str, Any] = {**current.display.to_dict(), **dict(display)}
            new_display = DisplayPrefs(**fields)

    new_surface_display = dict(current.surface_display)
    if surface_display is not None:
        for surface, sd in surface_display.items():
            if sd is None:
                new_surface_display.pop(surface, None)
            elif isinstance(sd, SurfaceDisplayPrefs):
                new_surface_display[surface] = sd
            else:
                unknown = set(sd) - SURFACE_DISPLAY_FIELDS
                if unknown:
                    raise ValueError(
                        f"Unknown surface_display field(s) for {surface!r}: "
                        f"{', '.join(sorted(unknown))}."
                    )
                base = new_surface_display.get(surface, SurfaceDisplayPrefs())
                merged: dict[str, Any] = {**base.to_dict(), **dict(sd)}
                new_surface_display[surface] = SurfaceDisplayPrefs(**merged)

    return Preferences(
        schema_version=SCHEMA_VERSION,
        target_overrides=new_overrides,
        layout=new_layout,
        display=new_display,
        surface_display=new_surface_display,
        reading_passage=reading_passage or current.reading_passage,
        reference_recordings=references,
    )


def persist_preferences_patch(
    *,
    target_overrides: Mapping[str, TargetOverride | None] | None = None,
    layout: Mapping[str, tuple[LayoutBlock, ...]] | None = None,
    display: DisplayPrefs | Mapping[str, str] | None = None,
    surface_display: SurfaceDisplayPatch | None = None,
    reading_passage: ReadingPassage | None = None,
    reference_recordings: Mapping[str, str | None] | None = None,
    if_match: str | None = None,
    path: Path | None = None,
) -> Preferences:
    """Lock-guarded read → merge → save of a partial preferences update.

    With ``if_match``, the write happens only when the stored preferences still
    have that entity tag (``preferences_etag``); otherwise it raises
    ``PreferencesConflictError`` and leaves the file unchanged. The read is
    strict: a read error propagates and leaves the file unchanged. An
    unparseable file stays in place through a rejected patch and is moved aside
    just before the defaults plus the patch replace it.
    """
    # Resolved through the module: tests redirect the path there.
    prefs_path = path or preferences.get_preferences_path()
    with locked_file(prefs_path):
        stored, unparseable = read_json_for_rewrite(prefs_path, dict)
        current = Preferences() if stored is None else preferences_from_dict(stored)
        if if_match is not None and preferences_etag(current) != if_match:
            raise PreferencesConflictError
        updated = apply_patch(
            current,
            target_overrides=target_overrides,
            layout=layout,
            display=display,
            surface_display=surface_display,
            reading_passage=reading_passage,
            reference_recordings=reference_recordings,
        )
        for recording in (reference_recordings or {}).values():
            if recording is not None and not analysis_resources.get().job_store.has_saved_session(
                recording
            ):
                raise ValueError("Choose a saved recording as the reference.")
        if unparseable:
            move_aside_unparseable(prefs_path)
        save_preferences(updated, prefs_path)
        return updated


def _move_references(path: Path, session_id: str, replacement: str | None) -> None:
    stored, _ = read_json_for_rewrite(path, dict)
    if stored is None:
        return
    current = preferences_from_dict(stored)
    changes = {
        goal: replacement
        for goal, recording in current.reference_recordings.items()
        if recording == session_id
    }
    if changes:
        save_preferences(apply_patch(current, reference_recordings=changes), path)


def clear_recording_references(session_id: str) -> None:
    path = preferences.get_preferences_path()
    with locked_file(path):
        _move_references(path, session_id, None)


def retire_rerun_source(store: JobStore, session_id: str, replacement: str) -> None:
    """Leave the source for the boot sweep if saving its new reference fails."""
    path = preferences.get_preferences_path()
    with locked_file(path):
        if store.has_saved_session(replacement):
            _move_references(path, session_id, replacement)
            # A concurrent patch must not select the source again before it disappears.
            store.delete(session_id, remember=True)
