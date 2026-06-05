"""DTOs for the web preferences endpoints (GET/PATCH /api/v1/preferences)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from vocal_analyzer.web.dto._base import BaseDTO
from vocal_analyzer.web.preferences import (
    DEFAULT_RESONANCE_UNIT,
    DEFAULT_TIMELINE_ZOOM,
    RESONANCE_UNITS,
    TIMELINE_ZOOMS,
)

ResonanceUnit = Literal["dispersion_hz", "vtl_cm"]
TimelineZoom = Literal["phrase", "full"]

# Keep the DTO Literals and the store's tuples from silently drifting apart —
# both membership and the chosen defaults.
assert set(RESONANCE_UNITS) == set(ResonanceUnit.__args__)  # type: ignore[attr-defined]
assert set(TIMELINE_ZOOMS) == set(TimelineZoom.__args__)  # type: ignore[attr-defined]
assert DEFAULT_RESONANCE_UNIT in ResonanceUnit.__args__  # type: ignore[attr-defined]
assert DEFAULT_TIMELINE_ZOOM in TimelineZoom.__args__  # type: ignore[attr-defined]


class TargetOverrideDTO(BaseDTO):
    low: float | None = None
    high: float | None = None
    anchor: float | None = None


class LayoutBlockDTO(BaseDTO):
    # min_length mirrors the domain LayoutBlock invariant so the strict API
    # boundary rejects empty ids/types itself, not via a downstream ValueError.
    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    fields: tuple[str, ...] = ()


class DisplayPrefsDTO(BaseDTO):
    resonance_unit: ResonanceUnit = DEFAULT_RESONANCE_UNIT  # type: ignore[assignment]
    default_timeline_zoom: TimelineZoom = DEFAULT_TIMELINE_ZOOM  # type: ignore[assignment]


class PreferencesPatch(BaseDTO):
    """Partial update. Omitted sections are untouched; a ``target_overrides``
    metric mapped to ``null`` clears that override."""

    target_overrides: dict[str, TargetOverrideDTO | None] | None = None
    layout: dict[str, tuple[LayoutBlockDTO, ...]] | None = None
    display: DisplayPrefsDTO | None = None
