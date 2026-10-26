"""DTOs for user configuration endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from vocal_analyzer.engine.analysis_types import SavedFormantMode, SibilantAnalysisMethod
from vocal_analyzer.engine.constants import (
    PITCH_CEILING_MAX,
    PITCH_CEILING_MIN,
    PITCH_FLOOR_MAX,
    PITCH_FLOOR_MIN,
)
from vocal_analyzer.web.dto._base import BaseDTO


class AppConfigView(BaseDTO):
    analysis_settings: dict[str, object]
    whisper_model: str
    whisper_backend: str
    supported_models: tuple[str, ...]
    supported_backends: tuple[str, ...]
    goal_profile: str
    goal_profile_chosen: bool
    # "legacy_default" while the feminine profile written for someone who never
    # chose a goal is unconfirmed; Home asks them once.
    goal_profile_origin: Literal["legacy_default", "tracking_default"] | None = None
    show_classification: bool
    # Which optional features are actually installed/available on this host,
    # computed per request via importlib.util.find_spec. Frontend consumption
    # is out of scope; the CLI `doctor` command reports the same signals.
    capabilities: dict[str, dict[str, bool]]


class ConfigUpdate(BaseDTO):
    whisper_model: str | None = None
    whisper_backend: str | None = None
    goal_profile: str | None = None
    show_classification: bool | None = None
    # Analysis defaults; /config reports the saved values in analysis_settings.
    pitch_floor: Annotated[float | None, Field(ge=PITCH_FLOOR_MIN, le=PITCH_FLOOR_MAX)] = None
    pitch_ceiling: Annotated[float | None, Field(ge=PITCH_CEILING_MIN, le=PITCH_CEILING_MAX)] = None
    formant_mode: SavedFormantMode | None = None
    sibilant_method: SibilantAnalysisMethod | None = None
