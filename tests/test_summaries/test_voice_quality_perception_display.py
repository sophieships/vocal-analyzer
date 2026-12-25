"""The voice-quality rating's row: what it claims, and severity's own typical error."""

from __future__ import annotations

import json
from importlib.resources import files

import pytest

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    PitchResult,
    VoiceQualityPerceptionResult,
)
from vocal_analyzer.perception.pvqd_voice_quality import PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE
from vocal_analyzer.summaries.metric_registry import build_metric_displays, metric_display_to_dict


def _display(model_version: str):
    result = AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0, sample_rate=44100, num_channels=1, file_path="/tmp/test.wav"
        ),
        pitch=PitchResult(
            mean=170.0,
            median=170.0,
            min=140.0,
            max=210.0,
            std_dev=30.0,
            range=70.0,
            percentage_voiced=0.85,
        ),
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
        voice_quality_perception=VoiceQualityPerceptionResult(
            severity=14.5,
            roughness=9.5,
            breathiness=4.5,
            strain=4.5,
            uncertainty_mae=6.2,
            model_name="pvqd-voice-quality",
            model_version=model_version,
        ),
    )
    return next(
        metric
        for metric in build_metric_displays(result)
        if metric.key == "voice_quality_perception"
    )


def test_the_row_is_externally_validated_and_not_about_gender():
    display = _display("pvqd-perception-v4")
    payload = metric_display_to_dict(display)

    assert display.label == "Voice-quality perception (PVQD)"
    assert "It is not about gender" in display.tooltip
    assert payload["extras"]["evidence_status"]["tier"] == "externally validated perception"
    assert "not perceived gender" in payload["extras"]["validation_boundary"]


@pytest.mark.parametrize(
    ("model_version", "error"),
    [("pvqd-perception-v3", "13.1"), ("pvqd-perception-v4", "13.7")],
)
def test_severity_shows_its_own_error_for_the_model_that_rated_the_take(model_version, error):
    """The reading stores the average error of four ratings (6.2 here); severity's own is shown."""
    assert _display(model_version).formatted_value == (
        f"14.5 / 100; typical held-out error (MAE) on PVQD: {error}"
    )


def test_severity_from_an_unknown_model_shows_no_error():
    display = _display("another-model")
    assert display.formatted_value == "14.5 / 100"
    assert "severity_mae" not in metric_display_to_dict(display)["extras"]


def test_the_shipped_model_shows_the_error_its_artifact_reports():
    """A retrained model needs its severity error in the display before it ships."""
    path = files("vocal_analyzer.perception") / PVQD_VOICE_QUALITY_ARTIFACT_RESOURCE
    artifact = json.loads(path.read_text())
    shown = metric_display_to_dict(_display(artifact["model_version"]))
    assert shown["extras"]["severity_mae"] == pytest.approx(
        artifact["target_mae"]["cape_v_severity"], abs=0.005
    )
