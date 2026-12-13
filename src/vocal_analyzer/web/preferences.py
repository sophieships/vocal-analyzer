"""Web-only structured user preferences (`preferences.json`).

A companion to ``config.py``. Where ``config.toml`` holds engine/CLI-shared
*scalars* (whisper model, goal profile, show_classification), this file
holds the redesign's *structured* presentation prefs: editable target-band
overrides, per-surface layout descriptors, and display preferences (resonance
unit, default timeline zoom). TOML is poor at the arrays-of-objects that layout
descriptors are, so this gets its own JSON document with a ``schema_version``
and migrate-on-load.

It follows the same tolerant **load → merge → save** shape as ``config.py``,
lock-guarded for read-modify-write, and lives beside ``config.toml`` in the
platform config dir. A missing or malformed file yields defaults (logged), so a
hand-edit can never brick the web UI.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, ClassVar, Literal, get_args

from annotated_types import MaxLen, MinLen
from platformdirs import user_config_dir

from vocal_analyzer.models.profiles import builtin_goal_profiles
from vocal_analyzer.storage.atomic import (
    atomic_write_text,
)
from vocal_analyzer.storage.paths import config_dir_override
from vocal_analyzer.web.layout_types import DISPLAY_SURFACES, LAYOUT_SURFACES, LayoutBlock
from vocal_analyzer.web.ui_catalog import sanitize_layout

logger = logging.getLogger(__name__)

CONFIG_APP_NAME = "vocal-analyzer"
PREFERENCES_FILENAME = "preferences.json"
SCHEMA_VERSION = 2
RecordingId = Annotated[str, MinLen(1), MaxLen(160)]

# Display-preference vocabularies. Kept here (not in the DTO) so the store is
# self-validating regardless of which entry point writes it. The Literal types
# also reach the browser as enums in the exported application schema.
ResonanceUnit = Literal["dispersion_hz", "vtl_cm"]
TimelineZoom = Literal["phrase", "full"]
RESONANCE_UNITS: tuple[ResonanceUnit, ...] = get_args(ResonanceUnit)
TIMELINE_ZOOMS: tuple[TimelineZoom, ...] = get_args(TimelineZoom)
DEFAULT_RESONANCE_UNIT: ResonanceUnit = "dispersion_hz"
# Phrase is the default; Full is a toggle
DEFAULT_TIMELINE_ZOOM: TimelineZoom = "phrase"

# Self-controlled feedback fading on the Practice surface: "guide" shows the
# live gauges, "glance" dims them (hover-to-peek), "blind" hides them for an
# ear-first take. Practice-only in meaning, but stored on the shared
# SurfaceDisplayPrefs so the field is uniform across surfaces (other surfaces
# simply never read it). Default "guide" keeps today's always-on behavior.
FeedbackMode = Literal["guide", "glance", "blind"]
FEEDBACK_MODES: tuple[FeedbackMode, ...] = get_args(FeedbackMode)
DEFAULT_FEEDBACK_MODE: FeedbackMode = "guide"
CHANT_LEVEL_MIN, CHANT_LEVEL_MAX = 1, 4
READING_PASSAGE_MAX_LENGTH = 500


@dataclass(frozen=True)
class ReadingPassage:
    __pydantic_config__: ClassVar[dict[str, str]] = {"extra": "forbid"}
    mode: Literal["standard", "custom"]
    text: Annotated[str, MaxLen(READING_PASSAGE_MAX_LENGTH)]

    def __post_init__(self) -> None:
        if self.mode not in ("standard", "custom"):
            raise ValueError("Reading passage mode must be standard or custom")
        if not isinstance(self.text, str) or len(self.text) > READING_PASSAGE_MAX_LENGTH:
            raise ValueError(
                f"Reading passage must be at most {READING_PASSAGE_MAX_LENGTH} characters"
            )


DEFAULT_READING_PASSAGE = ReadingPassage("standard", "")


@dataclass(frozen=True)
class TargetOverride:
    """A user override of a metric's target band (and optional exercise anchor).

    All fields optional so a partial edit is expressible. ``low``/``high``
    reshape the band the active profile targets; ``anchor`` feeds the exercise
    target derivation. Domain validation (low < high, clamp to the metric
    domain) lives at the Settings write path (PR 8); the store only enforces
    types and the low < high ordering when both are present.
    """

    low: float | None = None
    high: float | None = None
    anchor: float | None = None
    step_context: str | None = None

    def __post_init__(self) -> None:
        if self.step_context is not None and not isinstance(self.step_context, str):
            raise ValueError("step_context must be a string or null")
        for name in ("low", "high", "anchor"):
            value = getattr(self, name)
            if value is None:
                continue
            if isinstance(value, bool):  # bool is an int subclass; reject explicitly
                raise ValueError(f"TargetOverride.{name} must be a number, not a bool.")
            if not isinstance(value, int | float):
                raise ValueError(f"TargetOverride.{name} must be a number, got {value!r}.")
            if not math.isfinite(value):
                raise ValueError(f"TargetOverride.{name} must be a finite number, got {value!r}.")
        if self.low is not None and self.high is not None and not self.low < self.high:
            raise ValueError(
                f"TargetOverride requires low < high, got low={self.low}, high={self.high}."
            )

    def to_dict(self) -> dict[str, float | str]:
        values: dict[str, float | str] = {
            name: float(value)
            for name in ("low", "high", "anchor")
            if (value := getattr(self, name)) is not None
        }
        if self.step_context is not None:
            values["step_context"] = self.step_context
        return values


@dataclass(frozen=True)
class DisplayPrefs:
    """Display-only preferences (resonance unit + default timeline zoom)."""

    resonance_unit: ResonanceUnit = DEFAULT_RESONANCE_UNIT
    default_timeline_zoom: TimelineZoom = DEFAULT_TIMELINE_ZOOM

    def __post_init__(self) -> None:
        if self.resonance_unit not in RESONANCE_UNITS:
            raise ValueError(
                f"resonance_unit must be one of {RESONANCE_UNITS}, got {self.resonance_unit!r}."
            )
        if self.default_timeline_zoom not in TIMELINE_ZOOMS:
            raise ValueError(
                f"default_timeline_zoom must be one of {TIMELINE_ZOOMS}, "
                f"got {self.default_timeline_zoom!r}."
            )

    def to_dict(self) -> dict[str, str]:
        return {
            "resonance_unit": self.resonance_unit,
            "default_timeline_zoom": self.default_timeline_zoom,
        }


@dataclass(frozen=True)
class SurfaceDisplayPrefs:
    """Display state scoped to one surface: Practice's feedback mode, chant level and tour.

    Complements the global ``DisplayPrefs``, which holds app-wide display choices.
    """

    feedback_mode: FeedbackMode = DEFAULT_FEEDBACK_MODE
    chant_level: int = 1
    tour_seen: bool = False

    def __post_init__(self) -> None:
        if self.feedback_mode not in FEEDBACK_MODES:
            raise ValueError(
                f"feedback_mode must be one of {FEEDBACK_MODES}, got {self.feedback_mode!r}."
            )

        if (
            type(self.chant_level) is not int
            or not CHANT_LEVEL_MIN <= self.chant_level <= CHANT_LEVEL_MAX
        ):
            raise ValueError("chant_level must be an integer between 1 and 4")
        if not isinstance(self.tour_seen, bool):
            raise ValueError("tour_seen must be a boolean")

    def to_dict(self) -> dict[str, str | int | bool]:
        return {
            "feedback_mode": self.feedback_mode,
            "chant_level": self.chant_level,
            "tour_seen": self.tour_seen,
        }


@dataclass(frozen=True)
class Preferences:
    """The full preferences document."""

    schema_version: int = SCHEMA_VERSION
    target_overrides: Mapping[str, TargetOverride] = field(
        default_factory=lambda: MappingProxyType({})
    )
    layout: Mapping[str, tuple[LayoutBlock, ...]] = field(
        default_factory=lambda: MappingProxyType({})
    )
    display: DisplayPrefs = field(default_factory=DisplayPrefs)
    surface_display: Mapping[str, SurfaceDisplayPrefs] = field(
        default_factory=lambda: MappingProxyType({})
    )
    reading_passage: ReadingPassage = DEFAULT_READING_PASSAGE
    reference_recordings: Mapping[str, RecordingId] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "reference_recordings", MappingProxyType(dict(self.reference_recordings))
        )
        if not isinstance(self.target_overrides, MappingProxyType):
            object.__setattr__(
                self, "target_overrides", MappingProxyType(dict(self.target_overrides))
            )
        if not isinstance(self.layout, MappingProxyType):
            object.__setattr__(
                self,
                "layout",
                MappingProxyType(
                    {surface: tuple(blocks) for surface, blocks in self.layout.items()}
                ),
            )
        if not isinstance(self.surface_display, MappingProxyType):
            object.__setattr__(
                self, "surface_display", MappingProxyType(dict(self.surface_display))
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "target_overrides": {
                metric: override.to_dict() for metric, override in self.target_overrides.items()
            },
            "layout": {
                surface: [block.to_dict() for block in blocks]
                for surface, blocks in self.layout.items()
            },
            "display": self.display.to_dict(),
            "reference_recordings": dict(self.reference_recordings),
            "reading_passage": {
                "mode": self.reading_passage.mode,
                "text": self.reading_passage.text,
            },
            "surface_display": {
                surface: sd.to_dict() for surface, sd in self.surface_display.items()
            },
        }


def get_preferences_path() -> Path:
    """Return the absolute path to the preferences JSON file."""
    override = config_dir_override()
    if override is not None:
        return override / PREFERENCES_FILENAME
    return Path(user_config_dir(CONFIG_APP_NAME)) / PREFERENCES_FILENAME


# --- parsing (tolerant) ------------------------------------------------------


def _parse_target_overrides(raw: object) -> dict[str, TargetOverride]:
    if not isinstance(raw, dict):
        return {}
    overrides: dict[str, TargetOverride] = {}
    for metric, payload in raw.items():
        if not isinstance(metric, str) or not isinstance(payload, dict):
            logger.warning("Ignoring malformed target override for %r.", metric)
            continue
        try:
            overrides[metric] = TargetOverride(
                low=payload.get("low"),
                high=payload.get("high"),
                anchor=payload.get("anchor"),
                step_context=payload.get("step_context"),
            )
        except (ValueError, TypeError) as exc:
            logger.warning("Ignoring invalid target override for %r (%s).", metric, exc)
    return overrides


def _parse_layout(raw: object) -> dict[str, tuple[LayoutBlock, ...]]:
    if not isinstance(raw, dict):
        return {}
    layout: dict[str, tuple[LayoutBlock, ...]] = {}
    for surface, blocks in raw.items():
        if surface not in LAYOUT_SURFACES or not isinstance(blocks, list):
            logger.warning("Ignoring layout for unknown/malformed surface %r.", surface)
            continue
        parsed: list[LayoutBlock] = []
        for entry in blocks:
            if not isinstance(entry, dict):
                logger.warning("Ignoring malformed layout block on %r (not an object).", surface)
                continue
            try:
                fields = entry.get("fields", [])
                parsed.append(
                    LayoutBlock(
                        id=entry.get("id", ""),
                        type=entry.get("type", ""),
                        fields=tuple(fields) if isinstance(fields, list) else (),
                    )
                )
            except (ValueError, TypeError) as exc:
                logger.warning("Ignoring invalid layout block on %r (%s).", surface, exc)
        if parsed:
            layout[surface] = tuple(parsed)
    return layout


def _parse_surface_display(raw: object) -> dict[str, SurfaceDisplayPrefs]:
    if not isinstance(raw, dict):
        return {}
    parsed: dict[str, SurfaceDisplayPrefs] = {}
    for surface, payload in raw.items():
        if surface not in DISPLAY_SURFACES or not isinstance(payload, dict):
            logger.warning("Ignoring surface display prefs for unknown surface %r.", surface)
            continue
        # Per-field tolerance: one corrupt field falls back to its own default
        # (logged) without taking the surface's other, valid fields down with it.
        feedback_mode = payload.get("feedback_mode", DEFAULT_FEEDBACK_MODE)
        if feedback_mode not in FEEDBACK_MODES:
            logger.warning(
                "Ignoring invalid feedback_mode %r for surface %r.", feedback_mode, surface
            )
            feedback_mode = DEFAULT_FEEDBACK_MODE
        chant_level = payload.get("chant_level", 1)
        if type(chant_level) is not int or not CHANT_LEVEL_MIN <= chant_level <= CHANT_LEVEL_MAX:
            logger.warning("Ignoring invalid chant_level %r for surface %r.", chant_level, surface)
            chant_level = 1
        tour_seen = payload.get("tour_seen", False)
        if not isinstance(tour_seen, bool):
            logger.warning("Ignoring invalid tour_seen %r for surface %r.", tour_seen, surface)
            tour_seen = False
        parsed[surface] = SurfaceDisplayPrefs(
            feedback_mode=feedback_mode,
            chant_level=chant_level,
            tour_seen=tour_seen,
        )
    return parsed


def _parse_display(raw: object) -> DisplayPrefs:
    if not isinstance(raw, dict):
        return DisplayPrefs()
    try:
        return DisplayPrefs(
            resonance_unit=raw.get("resonance_unit", DEFAULT_RESONANCE_UNIT),
            default_timeline_zoom=raw.get("default_timeline_zoom", DEFAULT_TIMELINE_ZOOM),
        )
    except (ValueError, TypeError) as exc:
        logger.warning("Ignoring invalid display prefs (%s); using defaults.", exc)
        return DisplayPrefs()


def _parse_reading_passage(raw: object) -> ReadingPassage:
    if isinstance(raw, dict):
        try:
            return ReadingPassage(**raw)
        except (TypeError, ValueError) as exc:
            logger.warning("Ignoring invalid reading passage preferences (%s).", exc)
    return DEFAULT_READING_PASSAGE


def _migrate(data: dict[str, object]) -> dict[str, object]:
    """Bring an on-disk document up to the current schema version.

    Version stamping only: the catalog sanitation applied after parsing drops
    any layout block this build's catalog does not offer, so schema drift needs
    no per-block migration step here.
    """
    version = data.get("schema_version")
    if isinstance(version, int) and version > SCHEMA_VERSION:
        # A future build wrote this document; parsing it with this build's
        # logic will drop sections it doesn't know, and the next save writes
        # the truncated form back — make that diagnosable.
        logger.warning(
            "preferences document has schema_version=%s but this build supports %s; "
            "unknown settings may be dropped on the next save.",
            version,
            SCHEMA_VERSION,
        )
    data["schema_version"] = SCHEMA_VERSION
    return data


def _sanitize_saved_layout(
    layout: Mapping[str, tuple[LayoutBlock, ...]],
) -> dict[str, tuple[LayoutBlock, ...]]:
    sanitized_layout: dict[str, tuple[LayoutBlock, ...]] = {}
    for surface, blocks in layout.items():
        sanitized, corrections = sanitize_layout(surface, blocks)
        if corrections:
            logger.info("Sanitized saved %s layout: %s", surface, "; ".join(corrections))
        if sanitized:
            sanitized_layout[surface] = sanitized
    return sanitized_layout


def preferences_from_dict(data: dict[str, object]) -> Preferences:
    """Build a Preferences from a raw (already JSON-parsed) document."""
    migrated = _migrate(dict(data))
    parsed_layout = _parse_layout(migrated.get("layout"))
    references = migrated.get("reference_recordings")
    return Preferences(
        schema_version=SCHEMA_VERSION,
        target_overrides=_parse_target_overrides(migrated.get("target_overrides")),
        layout=_sanitize_saved_layout(parsed_layout),
        display=_parse_display(migrated.get("display")),
        surface_display=_parse_surface_display(migrated.get("surface_display")),
        reading_passage=_parse_reading_passage(migrated.get("reading_passage")),
        reference_recordings={
            key: recording
            for key, recording in (references.items() if isinstance(references, dict) else ())
            if key in builtin_goal_profiles()
            and isinstance(recording, str)
            and 0 < len(recording) <= 160
        },
    )


def load_preferences(path: Path | None = None) -> Preferences:
    """Load preferences, returning defaults on a missing or malformed file."""
    prefs_path = path or get_preferences_path()
    if not prefs_path.exists():
        return Preferences()
    try:
        with prefs_path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Failed to read preferences file %s (%s); using defaults.", prefs_path, exc)
        return Preferences()
    if not isinstance(data, dict):
        logger.warning("Preferences file %s is not an object; using defaults.", prefs_path)
        return Preferences()
    return preferences_from_dict(data)


def preferences_etag(prefs: Preferences) -> str:
    """Return the HTTP entity tag of ``prefs``: a quoted SHA-256 of its canonical JSON.

    A content hash keeps ``preferences.json`` free of a revision field, so files
    written by older builds or edited by hand still get a tag.
    """
    canonical = json.dumps(prefs.to_dict(), sort_keys=True, separators=(",", ":"))
    return '"' + hashlib.sha256(canonical.encode("utf-8")).hexdigest() + '"'


class PreferencesConflictError(Exception):
    """A conditional write named an entity tag that no longer matches the stored preferences."""


def save_preferences(prefs: Preferences, path: Path | None = None) -> Path:
    """Persist preferences as pretty JSON, creating parent dirs as needed."""
    prefs_path = path or get_preferences_path()
    # Crash-safe: a kill or full disk mid-save leaves the previous
    # preferences.json readable rather than a truncated, unparsable file.
    atomic_write_text(
        prefs_path,
        json.dumps(prefs.to_dict(), indent=2, sort_keys=True) + "\n",
    )
    return prefs_path


# The SurfaceDisplayPrefs fields a per-field surface_display patch may name.


__all__ = [
    "DisplayPrefs",
    "Preferences",
    "PreferencesConflictError",
    "SurfaceDisplayPrefs",
    "TargetOverride",
    "get_preferences_path",
    "load_preferences",
    "preferences_etag",
    "preferences_from_dict",
    "save_preferences",
]
