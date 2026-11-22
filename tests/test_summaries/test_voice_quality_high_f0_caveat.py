"""The "less reliable above 175 Hz" voice-quality caveat in the summary and the tooltip."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    PitchResult,
    VoiceQualityResult,
)
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import build_metric_displays

_CAVEAT = "It is less reliable when median pitch is above 175 Hz."


def _result(pitch_median: float) -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=pitch_median,
            median=pitch_median,
            min=pitch_median - 30,
            max=pitch_median + 30,
            std_dev=30.0,
            range=60.0,
            percentage_voiced=0.85,
            std_dev_semitones=3.2,
        ),
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            preferred_metric="h1_a3",
        ),
        measurement_warnings=[],
        spectral_tilt=4.8,
    )


def _voice_quality_tooltip(result: AnalysisResult) -> str:
    (display,) = [d for d in build_metric_displays(result) if d.key == "voice_quality"]
    return display.tooltip


@pytest.mark.parametrize("pitch_median", [150.0, 175.0])
def test_voice_at_or_below_175_hz_gets_no_reliability_caveat(pitch_median: float) -> None:
    result = _result(pitch_median)

    assert "Voice quality is described with H1*-A3* at 2.7 dB." in generate_summary(result)
    assert _CAVEAT not in generate_summary(result)
    assert "175 Hz" not in _voice_quality_tooltip(result)


def test_voice_above_175_hz_gets_the_reliability_caveat() -> None:
    result = _result(180.0)

    assert _CAVEAT in generate_summary(result)
    assert "Above a median pitch of 175 Hz" in _voice_quality_tooltip(result)
