"""DTOs for built-in voice-goal profile metadata."""

from __future__ import annotations

from vocal_analyzer.web.dto._base import BaseDTO


class TargetBandView(BaseDTO):
    """One profile target band, preserving integer and float wire values."""

    low: int | float
    high: int | float


class ProfileView(BaseDTO):
    key: str
    display_name: str
    description: str
    target_labels: dict[str, str]
    classify_metrics: tuple[str, ...]
    target_bands: dict[str, TargetBandView | None]


class ProfilesView(BaseDTO):
    profiles: tuple[ProfileView, ...]
    default_profile: str
