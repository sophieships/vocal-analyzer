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
    # A label SELECTS which band of the metric's ranges this profile targets;
    # it asserts a gender reference only for metrics also present in
    # classify_metrics. Expressiveness carries a label (it needs one to select
    # its band) but is deliberately not gender-classified — all three profiles
    # share one identical continuity band for it.
    target_labels: dict[str, str]
    classify_metrics: tuple[str, ...]
    target_bands: dict[str, TargetBandView | None]
    target_directions: dict[str, str]


class ProfilesView(BaseDTO):
    profiles: tuple[ProfileView, ...]
    default_profile: str
