"""DTOs for user configuration endpoints."""

from __future__ import annotations

from vocal_analyzer.web.dto._base import BaseDTO


class AppConfigView(BaseDTO):
    whisper_model: str
    whisper_backend: str
    supported_models: tuple[str, ...]
    supported_backends: tuple[str, ...]
    goal_profile: str
    show_classification: bool


class ConfigUpdate(BaseDTO):
    whisper_model: str | None = None
    whisper_backend: str | None = None
    goal_profile: str | None = None
    show_classification: bool | None = None
