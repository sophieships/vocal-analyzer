"""Tests for result data model serialization."""

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    PerVowelFormantAnalysis,
    PitchResult,
    WholeRecordingFormantAnalysis,
)


def _make_result() -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=180.0,
            median=178.5,
            min=150.0,
            max=220.0,
            std_dev=25.0,
            range=70.0,
            percentage_voiced=0.85,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=550.0,
                f2_median=1650.0,
                f3_median=2800.0,
                num_voiced_frames=100,
            ),
            per_vowel=PerVowelFormantAnalysis(
                aggregate=FormantAggregate(
                    f1_median=570.0,
                    f2_median=1725.0,
                    f3_median=2820.0,
                ),
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
        timestamp="2025-01-01T00:00:00+00:00",
    )


def test_round_trip_serialization():
    original = _make_result()
    data = original.to_dict()
    restored = AnalysisResult.from_dict(data)

    assert restored.audio_info.duration_seconds == original.audio_info.duration_seconds
    assert restored.pitch.median == original.pitch.median
    assert restored.formants.f2_median == original.formants.f2_median
    assert restored.harmonicity.mean_hnr_db == original.harmonicity.mean_hnr_db
    assert restored.timestamp == original.timestamp


def test_to_dict_structure():
    result = _make_result()
    data = result.to_dict()

    assert "audio_info" in data
    assert "pitch" in data
    assert "formants" in data
    assert "harmonicity" in data
    assert "timestamp" in data
    assert data["pitch"]["median"] == 178.5
    assert data["formants"]["f2_median"] == 1650.0
    assert data["formants"]["whole_recording"]["f2_median"] == 1650.0
    assert data["formants"]["per_vowel"]["aggregate"]["f2_median"] == 1725.0
