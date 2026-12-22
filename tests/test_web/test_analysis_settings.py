"""Tests for the AnalysisSettings DTO."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from vocal_analyzer.web.dto.analysis_settings import AnalysisSettings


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


def test_extra_fields_rejected():
    with pytest.raises(ValidationError):
        AnalysisSettings(unknown_field="x")


@pytest.mark.parametrize("ceiling", [1000, 16000])
def test_formant_ceiling_accepts_burg_limits(ceiling):
    assert AnalysisSettings(max_formant_hz=ceiling).max_formant_hz == ceiling


@pytest.mark.parametrize(
    "ceiling", [0, -1, 999.5, 16000.5, 1e9, float("inf"), float("-inf"), float("nan"), True, False]
)
def test_formant_ceiling_must_be_within_burg_limits(ceiling):
    with pytest.raises(ValidationError):
        AnalysisSettings(max_formant_hz=ceiling)
