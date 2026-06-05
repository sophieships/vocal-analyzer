"""Tests for the AnalysisSettings DTO."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings

DEFAULT_PROFILE = "feminine_reference"


def test_empty_settings_yield_defaults():
    settings = AnalysisSettings()
    config = settings.to_analysis_config(default_goal_profile=DEFAULT_PROFILE)
    assert config.goal_profile == DEFAULT_PROFILE
    # Pitch floor/ceiling default to the dataclass values
    assert config.pitch_floor == 75.0
    assert config.pitch_ceiling == 600.0


def test_string_bools_are_coerced():
    settings = AnalysisSettings(
        adaptive_pitch="true",
        optimize_formant_ceiling="0",
    )
    assert settings.adaptive_pitch is True
    assert settings.optimize_formant_ceiling is False


def test_invalid_bool_string_raises():
    with pytest.raises(ValidationError):
        AnalysisSettings(adaptive_pitch="maybe")


def test_pitch_floor_out_of_range():
    with pytest.raises(ValidationError):
        AnalysisSettings(pitch_floor=10)
    with pytest.raises(ValidationError):
        AnalysisSettings(pitch_floor=10_000)


def test_pitch_ceiling_out_of_range():
    with pytest.raises(ValidationError):
        AnalysisSettings(pitch_ceiling=50)  # below MIN
    with pytest.raises(ValidationError):
        AnalysisSettings(pitch_ceiling=10_000)  # above MAX


def test_unknown_speaker_similarity_method_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(speaker_similarity_method="bogus")


def test_pitch_ceiling_must_exceed_floor():
    with pytest.raises(ValidationError):
        AnalysisSettings(pitch_floor=300, pitch_ceiling=200)


def test_unknown_formant_mode_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(formant_mode="bogus")


def test_unknown_sibilant_method_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(sibilant_method="ultrasound")


def test_unknown_alignment_backend_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(alignment_backend="ctc")


def test_invalid_alignment_language_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(alignment_language="en_123")
    with pytest.raises(ValidationError):
        AnalysisSettings(alignment_language="en--us")
    with pytest.raises(ValidationError):
        AnalysisSettings(alignment_language="a-b")
    with pytest.raises(ValidationError):
        AnalysisSettings(alignment_language="en-toolongxx")


def test_unknown_whisper_model_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(whisper_model="xx-large")


def test_unknown_whisper_backend_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(whisper_backend="banana")


def test_unknown_goal_profile_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(goal_profile="not-a-profile")


def test_speaker_reference_validates_slug():
    with pytest.raises(ValidationError):
        AnalysisSettings(speaker_reference="My Reference")


def test_speaker_reference_implies_cosine():
    settings = AnalysisSettings(speaker_reference="my-baseline")
    config = settings.to_analysis_config(default_goal_profile=DEFAULT_PROFILE)
    assert config.speaker_reference_name == "my-baseline"
    assert config.speaker_similarity_method == "cosine"


def test_speaker_similarity_method_explicit_off_overrides_default():
    settings = AnalysisSettings(
        speaker_reference="my-baseline",
        speaker_similarity_method="off",
    )
    config = settings.to_analysis_config(default_goal_profile=DEFAULT_PROFILE)
    assert config.speaker_similarity_method == "off"


def test_empty_string_treated_as_none():
    settings = AnalysisSettings(
        formant_mode="",
        speaker_reference="",
        whisper_model="",
        whisper_backend="",
        goal_profile="",
    )
    assert settings.formant_mode is None
    assert settings.speaker_reference is None
    assert settings.whisper_model is None
    assert settings.whisper_backend is None
    assert settings.goal_profile is None


def test_alignment_empty_strings_treated_as_none():
    settings = AnalysisSettings(alignment_backend="", alignment_language="")
    assert settings.alignment_backend is None
    assert settings.alignment_language is None


def test_resolved_alignment_fields_fall_back_to_defaults():
    settings = AnalysisSettings()
    assert settings.resolved_alignment_backend() == "transcript"
    assert settings.resolved_alignment_language() == "en"


def test_resolved_alignment_fields_use_explicit_values():
    settings = AnalysisSettings(alignment_backend="mfa", alignment_language="FR")
    assert settings.resolved_alignment_backend() == "mfa"
    assert settings.resolved_alignment_language() == "fr"


def test_alignment_language_accepts_region_tags():
    settings = AnalysisSettings(alignment_language="EN-US")
    assert settings.alignment_language == "en-us"

    numeric_region = AnalysisSettings(alignment_language="en-419")
    assert numeric_region.alignment_language == "en-419"


def test_resolved_whisper_model_falls_back_to_default():
    settings = AnalysisSettings()
    assert settings.resolved_whisper_model(default="base") == "base"


def test_resolved_whisper_model_uses_explicit_value():
    settings = AnalysisSettings(whisper_model="small")
    assert settings.resolved_whisper_model(default="base") == "small"


def test_resolved_whisper_backend_falls_back_to_default():
    settings = AnalysisSettings()
    assert settings.resolved_whisper_backend(default="auto") == "auto"


def test_resolved_whisper_backend_uses_explicit_value():
    settings = AnalysisSettings(whisper_backend="mlx")
    assert settings.resolved_whisper_backend(default="auto") == "mlx"


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(unknown_field="x")


def test_settings_are_frozen_after_construction():
    """Post-construction mutation must not bypass the validators."""
    settings = AnalysisSettings(pitch_floor=80)
    with pytest.raises(ValidationError):
        settings.pitch_floor = 9999  # type: ignore[misc]


def test_full_round_trip_through_to_analysis_config():
    settings = AnalysisSettings(
        pitch_floor=80,
        pitch_ceiling=500,
        formant_mode="per_vowel",
        adaptive_pitch=True,
        optimize_formant_ceiling=False,
        goal_profile="masculine_reference",
        sibilant_method="off",
        speaker_reference="baseline",
        speaker_similarity_method="cosine",
        whisper_model="small",
        whisper_backend="faster-whisper",
    )
    config = settings.to_analysis_config(default_goal_profile=DEFAULT_PROFILE)
    assert config.pitch_floor == 80
    assert config.pitch_ceiling == 500
    assert config.formant_mode == "per_vowel"
    assert config.adaptive_pitch is True
    assert config.optimize_formant_ceiling is False
    assert config.goal_profile == "masculine_reference"
    assert config.sibilant_method == "off"
    assert config.speaker_reference_name == "baseline"
    assert config.speaker_similarity_method == "cosine"
