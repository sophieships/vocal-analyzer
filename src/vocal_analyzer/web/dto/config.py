"""DTOs for user configuration endpoints."""

from __future__ import annotations

from vocal_analyzer.web.dto._base import BaseDTO


class AppConfigView(BaseDTO):
    whisper_model: str
    supported_models: tuple[str, ...]
    goal_profile: str


class ConfigUpdate(BaseDTO):
    whisper_model: str | None = None
    goal_profile: str | None = None
