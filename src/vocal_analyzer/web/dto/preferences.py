"""DTOs for the web preferences endpoints (GET/PATCH /api/v1/preferences)."""

from __future__ import annotations

from pydantic import Field, StrictBool

from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.preferences import (
    CHANT_LEVEL_MAX,
    CHANT_LEVEL_MIN,
    DEFAULT_FEEDBACK_MODE,
    DEFAULT_RESONANCE_UNIT,
    DEFAULT_TIMELINE_ZOOM,
    FeedbackMode,
    ReadingPassage,
    RecordingId,
    ResonanceUnit,
    TimelineZoom,
)


class TargetOverrideDTO(BaseDTO):
    # Strict numbers, so a string such as "180" is refused rather than saved as a band.
    low: float | None = Field(default=None, strict=True)
    high: float | None = Field(default=None, strict=True)
    anchor: float | None = Field(default=None, strict=True)
    step_context: str | None = None


class LayoutBlockDTO(BaseDTO):
    # min_length mirrors the domain LayoutBlock invariant so the strict API
    # boundary rejects empty ids/types itself, not via a downstream ValueError.
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    fields: tuple[str, ...] = ()


class DisplayPrefsDTO(BaseDTO):
    # Both fields may be omitted from PATCH. Keep non-null Literal types so an
    # explicit JSON null retains the existing validation_failed semantics; the
    # handler uses model_fields_set to merge only fields actually supplied.
    resonance_unit: ResonanceUnit = DEFAULT_RESONANCE_UNIT
    default_timeline_zoom: TimelineZoom = DEFAULT_TIMELINE_ZOOM


class SurfaceDisplayDTO(BaseDTO):
    feedback_mode: FeedbackMode = DEFAULT_FEEDBACK_MODE
    chant_level: int = Field(default=1, ge=CHANT_LEVEL_MIN, le=CHANT_LEVEL_MAX, strict=True)
    tour_seen: StrictBool = False


class PreferencesPatch(BaseDTO):
    """Partial update. Omitted sections are untouched; a ``target_overrides``
    metric (or ``surface_display`` surface) mapped to ``null`` clears it."""

    target_overrides: dict[str, TargetOverrideDTO | None] | None = None
    layout: dict[str, tuple[LayoutBlockDTO, ...]] | None = None
    display: DisplayPrefsDTO | None = None
    surface_display: dict[str, SurfaceDisplayDTO | None] | None = None
    reading_passage: ReadingPassage | None = None
    reference_recordings: dict[str, RecordingId | None] | None = None
