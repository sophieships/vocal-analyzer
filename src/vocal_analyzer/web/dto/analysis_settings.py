"""Validated DTO for the dashboard sidebar form.

Consumed by ``POST /api/v1/jobs`` and ``POST /api/v1/sessions/{id}/jobs``
to translate multipart form fields into an ``AnalysisConfig``.

Multipart form fields arrive as strings, so the bool fields accept the
common truthy/falsy spellings via a pre-validator. Empty strings on
optional name/enum fields are coerced to ``None`` (they mean "client
sent an empty input, please use the default").
"""

from __future__ import annotations

import re
from typing import Annotated, Literal, cast

from pydantic import ConfigDict, Field, field_validator, model_validator

from vocal_analyzer.engine.alignment import DEFAULT_ALIGNMENT_LANGUAGE
from vocal_analyzer.engine.analyzer import (
    VALID_SIBILANT_ANALYSIS_METHODS,
    VALID_SPEAKER_SIMILARITY_METHODS,
    AnalysisConfig,
    SibilantAnalysisMethod,
    SpeakerSimilarityMethod,
)
from vocal_analyzer.engine.constants import (
    PITCH_CEILING_MAX,
    PITCH_CEILING_MIN,
    PITCH_FLOOR_MAX,
    PITCH_FLOOR_MIN,
)
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.models.profiles import validate_profile_key
from vocal_analyzer.storage.enrollments import sanitize_name
from vocal_analyzer.web.dto._base import BaseDTO

_TRUE_TOKENS = {"1", "true", "yes", "on"}
_FALSE_TOKENS = {"0", "false", "no", "off"}
_LANGUAGE_TAG_RE = re.compile(r"^[a-z]{2,3}(?:-[a-z0-9]{2,8})*$")


def _coerce_optional_bool(raw: object) -> object:
    """Permissive multipart-friendly bool coercion.

    Accepts native bools, common string spellings, and ``None``. Any other
    string raises ``ValueError`` so a typo in a form field surfaces as a
    422 instead of being silently treated as falsy.
    """
    if raw is None or isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token == "":
            return None
        if token in _TRUE_TOKENS:
            return True
        if token in _FALSE_TOKENS:
            return False
        raise ValueError(f"Invalid boolean value: {raw!r}")
    return raw


def _strip_to_none(raw: object) -> object:
    """Treat empty/whitespace-only strings as ``None`` for optional fields."""
    if isinstance(raw, str):
        stripped = raw.strip()
        return stripped or None
    return raw


class AnalysisSettings(BaseDTO):
    """Sidebar form values, before they're merged with persisted defaults.

    Every field is optional. ``None`` means "the client did not specify a
    preference; use the user-config default or the dataclass default".
    """

    # ``frozen=True`` prevents post-construction mutation: every value
    # has been validated by Pydantic at construction, and assigning a
    # new value via ``settings.pitch_floor = 9999`` would silently
    # bypass the bounds check. The DTO is request-scoped and never
    # mutated after construction in production code.
    model_config = ConfigDict(extra="forbid", frozen=True)

    pitch_floor: Annotated[
        float | None,
        Field(default=None, ge=PITCH_FLOOR_MIN, le=PITCH_FLOOR_MAX),
    ] = None
    pitch_ceiling: Annotated[
        float | None,
        Field(default=None, ge=PITCH_CEILING_MIN, le=PITCH_CEILING_MAX),
    ] = None
    formant_mode: Literal["whole", "per_vowel", "both"] | None = None
    adaptive_pitch: bool | None = None
    optimize_formant_ceiling: bool | None = None
    goal_profile: str | None = None
    sibilant_method: str | None = None
    alignment_backend: Literal["transcript", "mfa"] | None = None
    alignment_language: str | None = None
    speaker_similarity_method: str | None = None
    speaker_reference: str | None = None
    whisper_model: str | None = Field(default=None, validation_alias="model")
    whisper_backend: str | None = Field(default=None, validation_alias="backend")

    @field_validator(
        "adaptive_pitch",
        "optimize_formant_ceiling",
        mode="before",
    )
    @classmethod
    def _parse_bool(cls, raw: object) -> object:
        return _coerce_optional_bool(raw)

    @field_validator(
        "formant_mode",
        "goal_profile",
        "sibilant_method",
        "alignment_backend",
        "alignment_language",
        "speaker_similarity_method",
        "speaker_reference",
        "whisper_model",
        "whisper_backend",
        mode="before",
    )
    @classmethod
    def _empty_string_is_none(cls, raw: object) -> object:
        return _strip_to_none(raw)

    @field_validator("sibilant_method")
    @classmethod
    def _validate_sibilant_method(cls, value: str | None) -> str | None:
        if value is not None and value not in VALID_SIBILANT_ANALYSIS_METHODS:
            raise ValueError(
                "sibilant_method must be one of: " + ", ".join(VALID_SIBILANT_ANALYSIS_METHODS),
            )
        return value

    @field_validator("alignment_language")
    @classmethod
    def _validate_alignment_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.lower()
        if _LANGUAGE_TAG_RE.fullmatch(normalized) is None:
            raise ValueError("alignment_language must be a language tag")
        return normalized

    @field_validator("speaker_similarity_method")
    @classmethod
    def _validate_speaker_similarity_method(
        cls,
        value: str | None,
    ) -> str | None:
        if value is not None and value not in VALID_SPEAKER_SIMILARITY_METHODS:
            raise ValueError(
                "speaker_similarity_method must be one of: "
                + ", ".join(VALID_SPEAKER_SIMILARITY_METHODS),
            )
        return value

    @field_validator("speaker_reference")
    @classmethod
    def _validate_speaker_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            sanitize_name(value)
        except ValueError as exc:
            raise ValueError(f"speaker_reference invalid: {exc}") from exc
        return value

    @field_validator("goal_profile")
    @classmethod
    def _validate_goal_profile(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Mirrors the CLI: explicit values must be known built-ins.
        return validate_profile_key(value)

    @field_validator("whisper_model")
    @classmethod
    def _validate_whisper_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in SUPPORTED_MODELS:
            raise ValueError(
                f"Unsupported whisper model {value!r}. Choose from: {', '.join(SUPPORTED_MODELS)}",
            )
        return value

    @field_validator("whisper_backend")
    @classmethod
    def _validate_whisper_backend(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if value not in SUPPORTED_BACKENDS:
            raise ValueError(
                f"Unsupported whisper backend {value!r}. "
                f"Choose from: {', '.join(SUPPORTED_BACKENDS)}",
            )
        return value

    @model_validator(mode="after")
    def _check_pitch_window(self) -> AnalysisSettings:
        if (
            self.pitch_floor is not None
            and self.pitch_ceiling is not None
            and self.pitch_ceiling <= self.pitch_floor
        ):
            raise ValueError(
                "pitch_ceiling must be greater than pitch_floor",
            )
        return self

    def to_analysis_config(
        self,
        *,
        default_goal_profile: str,
    ) -> AnalysisConfig:
        """Merge these settings into a fully-formed ``AnalysisConfig``.

        Unset fields fall through to dataclass defaults; ``goal_profile``
        falls back to the persisted user-config default supplied by the
        caller (the route handler reads ``cli.config.load_config``).
        Supplying ``speaker_reference`` without an explicit
        ``speaker_similarity_method`` defaults the method to ``cosine``,
        matching the CLI behaviour.
        """
        resolved_profile = self.goal_profile or default_goal_profile
        config = AnalysisConfig(goal_profile=resolved_profile)

        if self.pitch_floor is not None:
            config.pitch_floor = self.pitch_floor
        if self.pitch_ceiling is not None:
            config.pitch_ceiling = self.pitch_ceiling
        if config.pitch_ceiling <= config.pitch_floor:
            # Catches the case where one side defaulted from the
            # dataclass and the other came from the form, producing
            # an inverted window the model_validator could not see.
            raise ValueError(
                "pitch_ceiling must be greater than pitch_floor",
            )

        if self.formant_mode is not None:
            config.formant_mode = self.formant_mode
        if self.adaptive_pitch is not None:
            config.adaptive_pitch = self.adaptive_pitch
        if self.optimize_formant_ceiling is not None:
            config.optimize_formant_ceiling = self.optimize_formant_ceiling
        if self.sibilant_method is not None:
            # The field_validator above guarantees membership in
            # VALID_SIBILANT_ANALYSIS_METHODS, so this str -> Literal cast is safe.
            config.sibilant_method = cast("SibilantAnalysisMethod", self.sibilant_method)

        if self.speaker_reference is not None:
            config.speaker_reference_name = self.speaker_reference

        if self.speaker_similarity_method is not None:
            config.speaker_similarity_method = cast(
                "SpeakerSimilarityMethod", self.speaker_similarity_method
            )
        elif config.speaker_reference_name is not None:
            config.speaker_similarity_method = "cosine"

        return config

    def resolved_whisper_model(self, *, default: str) -> str:
        """Return the explicitly-requested model or the persisted default."""
        return self.whisper_model or default

    def resolved_whisper_backend(self, *, default: str) -> str:
        """Return the explicitly-requested backend or the persisted default."""
        return self.whisper_backend or default

    def resolved_alignment_backend(self) -> str:
        """Return the requested alignment backend or the word-timestamp fallback."""
        return self.alignment_backend or "transcript"

    def resolved_alignment_language(self) -> str:
        """Return the requested alignment language or the conservative default."""
        return self.alignment_language or DEFAULT_ALIGNMENT_LANGUAGE


def analysis_settings_payload(
    config: AnalysisConfig,
    *,
    model: str,
    backend: str,
    alignment_backend: str = "transcript",
    alignment_language: str = DEFAULT_ALIGNMENT_LANGUAGE,
) -> dict[str, object]:
    """Record resolved analysis inputs using the submission field names."""
    return {
        "pitch_floor": config.pitch_floor,
        "pitch_ceiling": config.pitch_ceiling,
        "formant_mode": config.formant_mode,
        "adaptive_pitch": config.adaptive_pitch,
        "optimize_formant_ceiling": config.optimize_formant_ceiling,
        "goal_profile": config.goal_profile,
        "sibilant_method": config.sibilant_method,
        "speaker_similarity_method": config.speaker_similarity_method,
        "speaker_reference": config.speaker_reference_name,
        "model": model,
        "backend": backend,
        "alignment_backend": alignment_backend,
        "alignment_language": alignment_language,
    }
