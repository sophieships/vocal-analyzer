"""Tests for result data model serialization."""

import logging
from typing import get_args

import numpy as np
import pytest

from vocal_analyzer.models.results import (
    VALID_PREFERRED_METRICS,
    VALID_VOWEL_CLASS_NAMES,
    AnalysisResult,
    AudioInfo,
    F0TiltCoherence,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    IntensityResult,
    MetricEvidence,
    PerVowelEvidence,
    PerVowelFormantAnalysis,
    PitchResult,
    PreferredMetricName,
    SibilantResult,
    SpeakerSimilarityResult,
    VoiceQualityPerceptionResult,
    VoiceQualityResult,
    VowelClassName,
    VowelClassSummary,
    VowelSegment,
    WholeRecordingFormantAnalysis,
    _deserialize_optional_finite,
    _deserialize_optional_positive,
)


def _make_speaker_similarity() -> SpeakerSimilarityResult:
    return SpeakerSimilarityResult(
        cosine_similarity=0.8421,
        reference_name="my_target",
        embedding_model_name="wespeaker_voxceleb_resnet34",
        embedding_model_version="v1",
        reference_model_name="wespeaker_voxceleb_resnet34",
        reference_model_version="v1",
    )


def _make_result() -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
            recording_date="2025-01-01T00:00:00+00:00",
        ),
        pitch=PitchResult(
            mean=180.0,
            median=178.5,
            min=150.0,
            max=220.0,
            std_dev=25.0,
            range=70.0,
            percentage_voiced=0.85,
            std_dev_semitones=3.2,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=550.0,
                f2_median=1650.0,
                f3_median=2800.0,
                num_voiced_frames=100,
                f4_median=3600.0,
                formant_ceiling_hz=5250.0,
                formant_dispersion_hz=1125.0,
                vtl_cm=15.56,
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
        intensity=IntensityResult(mean_db=70.2),
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            preferred_metric="h1_a3",
        ),
        measurement_warnings=["High F0 can reduce Burg formant accuracy."],
        spectral_tilt=4.8,
        timestamp="2025-01-01T00:00:00+00:00",
    )


def test_metric_evidence_round_trip():
    evidence = MetricEvidence(confidence="low", reasons=["low_snr", "high_f0_burg_instability"])
    data = evidence.to_dict()
    assert data == {
        "confidence": "low",
        "reasons": ["low_snr", "high_f0_burg_instability"],
    }
    restored = MetricEvidence.from_dict(data)
    assert restored == evidence


def test_metric_evidence_invalid_confidence_raises():
    with pytest.raises(ValueError, match="confidence must be one of"):
        MetricEvidence(confidence="bogus")  # type: ignore[arg-type]


def test_metric_evidence_from_dict_unknown_confidence_degrades(caplog):
    with caplog.at_level(logging.WARNING):
        restored = MetricEvidence.from_dict({"confidence": "spicy", "reasons": []})
    assert restored.confidence == "unavailable"
    assert "Ignoring unrecognised MetricEvidence confidence" in caplog.text


def test_metric_evidence_from_dict_malformed_reasons_degrade():
    restored = MetricEvidence.from_dict({"confidence": "high", "reasons": "not-a-list"})
    assert restored.reasons == ()


def test_metric_evidence_coerces_list_reasons_to_tuple():
    # Engine code builds reasons as a list then passes it to the
    # constructor; the frozen dataclass stores them as a tuple so callers
    # can't mutate them in place afterwards.
    source_list = ["low_snr"]
    evidence = MetricEvidence(confidence="low", reasons=source_list)
    assert evidence.reasons == ("low_snr",)
    assert isinstance(evidence.reasons, tuple)
    source_list.append("ignored")
    assert evidence.reasons == ("low_snr",)


@pytest.mark.parametrize("method", ["energy", "word_gated", "phone_gated"])
def test_sibilant_result_round_trip(method: str) -> None:
    original = SibilantResult(
        center_of_gravity_hz=7234.5,
        spread_hz=918.2,
        skewness=0.31,
        kurtosis=2.84,
        segment_count=4,
        total_duration_s=0.32,
        method=method,  # type: ignore[arg-type]
    )

    data = original.to_dict()
    assert data == {
        "center_of_gravity_hz": 7234.5,
        "spread_hz": 918.2,
        "skewness": 0.31,
        "kurtosis": 2.84,
        "segment_count": 4,
        "total_duration_s": 0.32,
        "method": method,
    }
    assert SibilantResult.from_dict(data) == original


def test_voice_quality_perception_result_round_trip() -> None:
    original = VoiceQualityPerceptionResult(
        severity=14.5,
        roughness=9.5,
        breathiness=4.5,
        strain=4.5,
        uncertainty_mae=6.2,
        model_name="pvqd-voice-quality",
        model_version="v1",
    )

    data = original.to_dict()

    assert data["evidence_status"] == "externally_validated"
    assert "not perceived gender" in data["validation_boundary"]
    assert VoiceQualityPerceptionResult.from_dict(data) == original


def test_voice_quality_perception_result_rejects_nonfinite_values() -> None:
    with pytest.raises(ValueError, match="severity must be finite"):
        VoiceQualityPerceptionResult(
            severity=float("nan"),
            roughness=9.5,
            breathiness=4.5,
            strain=4.5,
            uncertainty_mae=6.2,
            model_name="pvqd-voice-quality",
            model_version="v1",
        )


@pytest.mark.parametrize(
    ("field_name", "bad_value"),
    [
        ("center_of_gravity_hz", float("nan")),
        ("center_of_gravity_hz", 0.0),
        ("spread_hz", float("inf")),
        ("spread_hz", -1.0),
        ("skewness", float("nan")),
        ("kurtosis", float("-inf")),
        ("total_duration_s", 0.0),
        ("total_duration_s", -0.1),
    ],
)
def test_sibilant_result_rejects_invalid_metrics(field_name: str, bad_value: float) -> None:
    kwargs = {
        "center_of_gravity_hz": 7200.0,
        "spread_hz": 900.0,
        "skewness": 0.1,
        "kurtosis": 2.5,
        "segment_count": 2,
        "total_duration_s": 0.2,
    }
    kwargs[field_name] = bad_value

    with pytest.raises(ValueError):
        SibilantResult(**kwargs)


@pytest.mark.parametrize("segment_count", [0, -1])
def test_sibilant_result_rejects_non_positive_segment_count(
    segment_count: int,
) -> None:
    with pytest.raises(ValueError, match="segment_count must be positive"):
        SibilantResult(
            center_of_gravity_hz=7200.0,
            spread_hz=900.0,
            skewness=0.1,
            kurtosis=2.5,
            segment_count=segment_count,
            total_duration_s=0.2,
        )


def test_sibilant_result_rejects_unknown_method() -> None:
    with pytest.raises(ValueError, match="method must be one of"):
        SibilantResult(
            center_of_gravity_hz=7200.0,
            spread_hz=900.0,
            skewness=0.1,
            kurtosis=2.5,
            segment_count=2,
            total_duration_s=0.2,
            method="neural",  # type: ignore[arg-type]
        )


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"center_of_gravity_hz": "bad"},
        {
            "center_of_gravity_hz": 7200.0,
            "spread_hz": 900.0,
            "skewness": 0.1,
            "kurtosis": 2.5,
            "segment_count": 2,
            "total_duration_s": 0.2,
            "method": "neural",
        },
    ],
)
def test_sibilant_result_from_dict_malformed_payload_degrades(
    payload: dict,
) -> None:
    assert SibilantResult.from_dict(payload) is None


def test_analysis_result_round_trip_with_sibilants() -> None:
    result = _make_result()
    result.sibilants = SibilantResult(
        center_of_gravity_hz=7234.5,
        spread_hz=918.2,
        skewness=0.31,
        kurtosis=2.84,
        segment_count=4,
        total_duration_s=0.32,
    )

    data = result.to_dict()
    assert data["sibilants"]["center_of_gravity_hz"] == 7234.5

    restored = AnalysisResult.from_dict(data)
    assert restored.sibilants == result.sibilants


def test_analysis_result_round_trip_with_voice_quality_perception() -> None:
    result = _make_result()
    result.voice_quality_perception = VoiceQualityPerceptionResult(
        severity=14.5,
        roughness=9.5,
        breathiness=4.5,
        strain=4.5,
        uncertainty_mae=6.2,
        model_name="pvqd-voice-quality",
        model_version="v1",
    )

    data = result.to_dict()
    restored = AnalysisResult.from_dict(data)

    assert data["voice_quality_perception"]["severity"] == 14.5
    assert restored.voice_quality_perception == result.voice_quality_perception


def test_analysis_result_from_dict_backward_compat_without_sibilants() -> None:
    data = _make_result().to_dict()
    data.pop("sibilants", None)

    assert AnalysisResult.from_dict(data).sibilants is None


def test_analysis_result_from_dict_malformed_sibilants_degrades(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _make_result().to_dict()
    data["sibilants"] = {"center_of_gravity_hz": "bad"}

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        result = AnalysisResult.from_dict(data)

    assert result.sibilants is None
    assert "Ignoring malformed SibilantResult payload" in caplog.text


def test_speaker_similarity_result_round_trip() -> None:
    original = _make_speaker_similarity()

    data = original.to_dict()
    assert data == {
        "cosine_similarity": 0.8421,
        "reference_name": "my_target",
        "embedding_model_name": "wespeaker_voxceleb_resnet34",
        "embedding_model_version": "v1",
        "reference_model_name": "wespeaker_voxceleb_resnet34",
        "reference_model_version": "v1",
    }
    assert SpeakerSimilarityResult.from_dict(data) == original


@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_speaker_similarity_result_rejects_non_finite(bad_value: float) -> None:
    with pytest.raises(ValueError, match="cosine_similarity must be finite"):
        SpeakerSimilarityResult(
            cosine_similarity=bad_value,
            reference_name="r",
            embedding_model_name="m",
            embedding_model_version="v",
            reference_model_name="m",
            reference_model_version="v",
        )


@pytest.mark.parametrize("bad_value", [-1.0001, 1.0001, 2.0, -3.0])
def test_speaker_similarity_result_rejects_out_of_range(bad_value: float) -> None:
    with pytest.raises(ValueError, match=r"between -1\.0 and 1\.0"):
        SpeakerSimilarityResult(
            cosine_similarity=bad_value,
            reference_name="r",
            embedding_model_name="m",
            embedding_model_version="v",
            reference_model_name="m",
            reference_model_version="v",
        )


@pytest.mark.parametrize(
    "field_name",
    [
        "reference_name",
        "embedding_model_name",
        "embedding_model_version",
        "reference_model_name",
        "reference_model_version",
    ],
)
def test_speaker_similarity_result_rejects_empty_strings(field_name: str) -> None:
    kwargs = {
        "cosine_similarity": 0.5,
        "reference_name": "r",
        "embedding_model_name": "m",
        "embedding_model_version": "v",
        "reference_model_name": "m",
        "reference_model_version": "v",
    }
    kwargs[field_name] = ""

    with pytest.raises(ValueError, match=f"{field_name} must be a non-empty string"):
        SpeakerSimilarityResult(**kwargs)


def test_speaker_similarity_result_tolerates_unknown_keys() -> None:
    payload = {
        **_make_speaker_similarity().to_dict(),
        "extra_field": "ignored",
    }
    assert SpeakerSimilarityResult.from_dict(payload) == _make_speaker_similarity()


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"cosine_similarity": "bad"},
        {
            "cosine_similarity": 5.0,
            "reference_name": "r",
            "embedding_model_name": "m",
            "embedding_model_version": "v",
            "reference_model_name": "m",
            "reference_model_version": "v",
        },
        {
            "cosine_similarity": 0.5,
            "reference_name": "",
            "embedding_model_name": "m",
            "embedding_model_version": "v",
            "reference_model_name": "m",
            "reference_model_version": "v",
        },
    ],
)
def test_speaker_similarity_result_from_dict_malformed_payload_degrades(
    payload: dict,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        assert SpeakerSimilarityResult.from_dict(payload) is None

    assert "Ignoring malformed SpeakerSimilarityResult payload" in caplog.text


def test_analysis_result_round_trip_with_speaker_similarity() -> None:
    result = _make_result()
    result.speaker_similarity = _make_speaker_similarity()

    data = result.to_dict()
    assert data["speaker_similarity"]["cosine_similarity"] == 0.8421
    assert data["speaker_similarity"]["reference_name"] == "my_target"

    restored = AnalysisResult.from_dict(data)
    assert restored.speaker_similarity == result.speaker_similarity


def test_analysis_result_from_dict_backward_compat_without_speaker_similarity() -> None:
    data = _make_result().to_dict()
    data.pop("speaker_similarity", None)

    assert AnalysisResult.from_dict(data).speaker_similarity is None


def test_analysis_result_to_dict_omits_speaker_similarity_when_absent() -> None:
    data = _make_result().to_dict()
    assert "speaker_similarity" not in data


def test_analysis_result_from_dict_malformed_speaker_similarity_degrades(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _make_result().to_dict()
    data["speaker_similarity"] = {"cosine_similarity": "bad"}

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        result = AnalysisResult.from_dict(data)

    assert result.speaker_similarity is None
    assert "Ignoring malformed SpeakerSimilarityResult payload" in caplog.text


def test_analysis_result_from_dict_ignores_non_dict_speaker_similarity(
    caplog: pytest.LogCaptureFixture,
) -> None:
    data = _make_result().to_dict()
    data["speaker_similarity"] = "not-a-dict"

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        result = AnalysisResult.from_dict(data)

    assert result.speaker_similarity is None
    assert "speaker_similarity payload is str, not dict" in caplog.text


def test_analysis_result_metric_evidence_round_trip():
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(
            confidence="low",
            reasons=["high_f0_burg_instability"],
        ),
    }
    data = result.to_dict()
    assert data["metric_evidence"]["pitch"] == {
        "confidence": "high",
        "reasons": [],
    }
    assert data["metric_evidence"]["resonance"] == {
        "confidence": "low",
        "reasons": ["high_f0_burg_instability"],
    }
    restored = AnalysisResult.from_dict(data)
    assert restored.metric_evidence == result.metric_evidence


def test_analysis_result_from_dict_legacy_payload_without_metric_evidence():
    original = _make_result()
    data = original.to_dict()
    assert "metric_evidence" not in data
    restored = AnalysisResult.from_dict(data)
    assert restored.metric_evidence == {}


def test_analysis_result_default_goal_profile_omitted_from_payload():
    """Default profile is the unwritten contract; only emit when changed."""
    original = _make_result()
    data = original.to_dict()
    assert "goal_profile" not in data
    restored = AnalysisResult.from_dict(data)
    assert restored.goal_profile == "feminine_reference"


def test_analysis_result_round_trips_non_default_goal_profile():
    original = _make_result()
    original.goal_profile = "masculine_reference"
    data = original.to_dict()
    assert data["goal_profile"] == "masculine_reference"
    restored = AnalysisResult.from_dict(data)
    assert restored.goal_profile == "masculine_reference"


# ── F0TiltCoherence ──────────────────────────────────────────────────────


def test_f0_tilt_coherence_round_trip():
    original = F0TiltCoherence(score=0.82, classification="matched")
    restored = F0TiltCoherence.from_dict(original.to_dict())
    assert restored == original


def test_f0_tilt_coherence_to_dict_has_only_score_and_classification():
    data = F0TiltCoherence(score=0.5, classification="neutral").to_dict()
    assert data == {"score": 0.5, "classification": "neutral"}


def test_f0_tilt_coherence_rejects_score_outside_unit_interval():
    with pytest.raises(ValueError, match=r"score must be between 0\.0 and 1\.0"):
        F0TiltCoherence(score=1.5, classification="matched")
    with pytest.raises(ValueError, match=r"score must be between 0\.0 and 1\.0"):
        F0TiltCoherence(score=-0.1, classification="matched")


def test_f0_tilt_coherence_rejects_unknown_classification():
    with pytest.raises(ValueError, match="classification must be one of"):
        F0TiltCoherence(score=0.5, classification="nebulous")  # type: ignore[arg-type]


def test_f0_tilt_coherence_from_dict_drops_malformed_score(caplog):
    with caplog.at_level(logging.WARNING):
        restored = F0TiltCoherence.from_dict({"score": "not-a-number", "classification": "matched"})
    assert restored is None
    assert "malformed F0TiltCoherence score" in caplog.text


def test_f0_tilt_coherence_from_dict_drops_out_of_range_score(caplog):
    with caplog.at_level(logging.WARNING):
        restored = F0TiltCoherence.from_dict({"score": 1.5, "classification": "matched"})
    assert restored is None
    assert "out of range" in caplog.text


def test_f0_tilt_coherence_from_dict_drops_unknown_classification(caplog):
    with caplog.at_level(logging.WARNING):
        restored = F0TiltCoherence.from_dict({"score": 0.8, "classification": "wibble"})
    assert restored is None
    assert "unrecognised F0TiltCoherence classification" in caplog.text


def test_analysis_result_round_trips_f0_tilt_coherence():
    original = _make_result()
    original.f0_tilt_coherence = F0TiltCoherence(score=0.82, classification="matched")
    data = original.to_dict()
    assert data["f0_tilt_coherence"]["score"] == 0.82
    restored = AnalysisResult.from_dict(data)
    assert restored.f0_tilt_coherence == original.f0_tilt_coherence


def test_analysis_result_default_f0_tilt_coherence_omitted_from_payload():
    original = _make_result()
    assert original.f0_tilt_coherence is None
    data = original.to_dict()
    assert "f0_tilt_coherence" not in data
    restored = AnalysisResult.from_dict(data)
    assert restored.f0_tilt_coherence is None


def test_analysis_result_from_dict_malformed_f0_tilt_coherence_degrades(caplog):
    original = _make_result()
    data = original.to_dict()
    data["f0_tilt_coherence"] = "not-a-dict"
    with caplog.at_level(logging.WARNING):
        restored = AnalysisResult.from_dict(data)
    assert restored.f0_tilt_coherence is None
    assert "f0_tilt_coherence payload is str" in caplog.text


def test_analysis_result_from_dict_unknown_goal_profile_degrades(caplog):
    """A renamed/removed profile in stored history must not crash rendering."""
    original = _make_result()
    data = original.to_dict()
    data["goal_profile"] = "totally_unknown_future_profile"
    with caplog.at_level(logging.WARNING):
        restored = AnalysisResult.from_dict(data)
    assert restored.goal_profile == "feminine_reference"
    assert "totally_unknown_future_profile" in caplog.text
    assert "falling back" in caplog.text


def test_analysis_result_from_dict_malformed_metric_evidence_degrades(caplog):
    original = _make_result()
    data = original.to_dict()
    data["metric_evidence"] = "not-a-dict"
    with caplog.at_level(logging.WARNING):
        restored = AnalysisResult.from_dict(data)
    assert restored.metric_evidence == {}
    assert "metric_evidence payload is str" in caplog.text


def test_analysis_result_from_dict_skips_non_dict_entries(caplog):
    original = _make_result()
    data = original.to_dict()
    data["metric_evidence"] = {
        "pitch": {"confidence": "high", "reasons": []},
        "resonance": "garbage",
    }
    with caplog.at_level(logging.WARNING):
        restored = AnalysisResult.from_dict(data)
    assert set(restored.metric_evidence.keys()) == {"pitch"}
    assert "metric_evidence['resonance'] payload is str" in caplog.text


def test_per_vowel_evidence_round_trip():
    evidence = PerVowelEvidence(
        segment_count=12,
        vowel_class_count=4,
        mean_stability=0.78,
        language_model="english_heuristic",
    )
    restored = PerVowelEvidence.from_dict(evidence.to_dict())
    assert restored == evidence


def test_per_vowel_evidence_rejects_negative_counts():
    with pytest.raises(ValueError, match="segment_count must be non-negative"):
        PerVowelEvidence(segment_count=-1, vowel_class_count=0)
    with pytest.raises(ValueError, match="vowel_class_count must be non-negative"):
        PerVowelEvidence(segment_count=0, vowel_class_count=-1)


def test_per_vowel_evidence_from_dict_defaults_language_model():
    restored = PerVowelEvidence.from_dict({"segment_count": 3, "vowel_class_count": 2})
    assert restored.language_model == "english_heuristic"
    assert restored.mean_stability is None


def test_per_vowel_formant_analysis_round_trips_evidence():
    original = PerVowelFormantAnalysis(
        aggregate=FormantAggregate(f1_median=520.0, f2_median=1650.0, f3_median=2800.0),
        evidence=PerVowelEvidence(
            segment_count=8,
            vowel_class_count=3,
            mean_stability=0.82,
        ),
    )
    restored = PerVowelFormantAnalysis.from_dict(original.to_dict())
    assert restored.evidence == original.evidence


def test_per_vowel_formant_analysis_legacy_payload_has_none_evidence():
    original = PerVowelFormantAnalysis(
        aggregate=FormantAggregate(f1_median=520.0, f2_median=1650.0, f3_median=2800.0),
    )
    data = original.to_dict()
    assert "evidence" not in data
    restored = PerVowelFormantAnalysis.from_dict(data)
    assert restored.evidence is None


def test_per_vowel_formant_analysis_malformed_evidence_degrades(caplog):
    payload = {
        "aggregate": {"f1_median": 500.0, "f2_median": 1600.0, "f3_median": 2800.0},
        "evidence": "not-a-dict",
    }
    with caplog.at_level(logging.WARNING):
        restored = PerVowelFormantAnalysis.from_dict(payload)
    assert restored.evidence is None
    assert "per-vowel evidence payload is str" in caplog.text


def test_per_vowel_formant_analysis_invalid_evidence_fields_degrade(caplog):
    # A dict-shaped but value-invalid payload would raise inside
    # PerVowelEvidence.__post_init__ (negative counts). Confirm the outer
    # from_dict catches that and logs rather than propagating.
    payload = {
        "aggregate": {"f1_median": 500.0, "f2_median": 1600.0, "f3_median": 2800.0},
        "evidence": {
            "segment_count": -1,
            "vowel_class_count": 0,
            "language_model": "english_heuristic",
        },
    }
    with caplog.at_level(logging.WARNING):
        restored = PerVowelFormantAnalysis.from_dict(payload)
    assert restored.evidence is None
    assert "Malformed per-vowel evidence payload" in caplog.text


def test_round_trip_serialization():
    original = _make_result()
    original.voiced_times = np.array([0.1, 0.2, 0.3])
    data = original.to_dict()
    restored = AnalysisResult.from_dict(data)

    assert restored.audio_info.duration_seconds == original.audio_info.duration_seconds
    assert restored.audio_info.recording_date == original.audio_info.recording_date
    assert restored.pitch.median == original.pitch.median
    assert restored.pitch.std_dev_semitones == original.pitch.std_dev_semitones
    assert restored.formants.f2_median == original.formants.f2_median
    assert restored.harmonicity.mean_hnr_db == original.harmonicity.mean_hnr_db
    assert restored.intensity == original.intensity
    assert restored.voice_quality == original.voice_quality
    assert restored.measurement_warnings == original.measurement_warnings
    assert restored.spectral_tilt == original.spectral_tilt
    assert restored.timestamp == original.timestamp
    # voiced_times is a deliberate in-process sidecar: to_dict omits it
    # and from_dict never rehydrates it. Locked in here so a future
    # refactor that starts serializing it (or silently drops the round-
    # trip assertion) trips this test.
    assert "voiced_times" not in data
    assert restored.voiced_times is None


def test_audio_info_from_dict_without_recording_date():
    data = {
        "duration_seconds": 5.0,
        "sample_rate": 44100,
        "num_channels": 1,
        "file_path": "/tmp/test.wav",
    }
    info = AudioInfo.from_dict(data)
    assert info.recording_date is None


def test_to_dict_structure():
    result = _make_result()
    data = result.to_dict()

    assert "audio_info" in data
    assert "pitch" in data
    assert "formants" in data
    assert "harmonicity" in data
    assert data["intensity"]["mean_db"] == 70.2
    assert data["voice_quality"]["raw_h1_h2_db"] == 4.8
    assert data["voice_quality"]["corrected_h1_h2_db"] == 3.9
    assert data["voice_quality"]["h1_a3_db"] == 2.7
    assert data["voice_quality"]["preferred_metric"] == "h1_a3"
    assert data["measurement_warnings"] == ["High F0 can reduce Burg formant accuracy."]
    assert data["spectral_tilt"] == 4.8
    assert "timestamp" in data
    assert data["pitch"]["median"] == 178.5
    assert data["pitch"]["std_dev_semitones"] == 3.2
    assert data["formants"]["f2_median"] == 1650.0
    assert data["formants"]["whole_recording"]["f2_median"] == 1650.0
    assert data["formants"]["per_vowel"]["aggregate"]["f2_median"] == 1725.0
    assert data["formants"]["f4_median"] == 3600.0
    assert data["formants"]["formant_ceiling_hz"] == 5250.0
    assert data["formants"]["formant_dispersion_hz"] == 1125.0
    assert data["formants"]["vtl_cm"] == 15.56


def test_pitch_result_from_dict_defaults_missing_semitone_variability_to_none():
    pitch = PitchResult.from_dict(
        {
            "mean": 180.0,
            "median": 178.5,
            "min": 150.0,
            "max": 220.0,
            "std_dev": 25.0,
            "range": 70.0,
            "percentage_voiced": 0.85,
        }
    )

    assert pitch.std_dev_semitones is None


def test_pitch_result_round_trip_with_adaptive_fields():
    pitch = PitchResult(
        mean=200.0,
        median=199.5,
        min=190.0,
        max=210.0,
        std_dev=5.0,
        range=20.0,
        percentage_voiced=0.9,
        std_dev_semitones=1.5,
        effective_floor_hz=140.0,
        effective_ceiling_hz=310.0,
    )

    data = pitch.to_dict()
    assert data["effective_floor_hz"] == 140.0
    assert data["effective_ceiling_hz"] == 310.0

    restored = PitchResult.from_dict(data)
    assert restored.effective_floor_hz == 140.0
    assert restored.effective_ceiling_hz == 310.0


def test_pitch_result_legacy_payload_without_adaptive_fields():
    pitch = PitchResult.from_dict(
        {
            "mean": 180.0,
            "median": 178.5,
            "min": 150.0,
            "max": 220.0,
            "std_dev": 25.0,
            "range": 70.0,
            "percentage_voiced": 0.85,
            "std_dev_semitones": 3.2,
        }
    )

    assert pitch.effective_floor_hz is None
    assert pitch.effective_ceiling_hz is None


def test_pitch_result_to_dict_omits_none_adaptive_fields():
    pitch = PitchResult(
        mean=180.0,
        median=178.5,
        min=150.0,
        max=220.0,
        std_dev=25.0,
        range=70.0,
        percentage_voiced=0.85,
    )

    data = pitch.to_dict()
    assert "effective_floor_hz" not in data
    assert "effective_ceiling_hz" not in data


def test_pitch_result_legacy_payload_with_min_p5_hz_loads_cleanly():
    """Stored payloads from before min_p5_hz retirement must still
    rehydrate cleanly — the retired key is silently ignored, not raised."""
    pitch = PitchResult.from_dict(
        {
            "mean": 180.0,
            "median": 178.5,
            "min": 150.0,
            "max": 220.0,
            "std_dev": 25.0,
            "range": 70.0,
            "percentage_voiced": 0.85,
            "std_dev_semitones": 3.2,
            "min_p5_hz": 175.0,
        }
    )

    assert pitch.median == 178.5


def test_pitch_result_round_trip_with_percentile_and_pdq_fields():
    """Round-trip the distribution-first F0 summary fields."""
    pitch = PitchResult(
        mean=200.0,
        median=199.5,
        min=130.0,
        max=240.0,
        std_dev=15.0,
        range=110.0,
        percentage_voiced=0.92,
        std_dev_semitones=2.1,
        p5_hz=180.0,
        p25_hz=190.0,
        p75_hz=210.0,
        p95_hz=225.0,
        iqr_hz=20.0,
        pitch_dynamism_quotient=0.075,
    )

    data = pitch.to_dict()
    assert data["p5_hz"] == 180.0
    assert data["p25_hz"] == 190.0
    assert data["p75_hz"] == 210.0
    assert data["p95_hz"] == 225.0
    assert data["iqr_hz"] == 20.0
    assert data["pitch_dynamism_quotient"] == 0.075

    restored = PitchResult.from_dict(data)
    assert restored.p5_hz == 180.0
    assert restored.p25_hz == 190.0
    assert restored.p75_hz == 210.0
    assert restored.p95_hz == 225.0
    assert restored.iqr_hz == 20.0
    assert restored.pitch_dynamism_quotient == 0.075


def test_pitch_result_legacy_payload_without_percentile_fields():
    """Payloads from before percentile/PDQ fields must rehydrate with
    all new percentile fields defaulting to None, not raise."""
    pitch = PitchResult.from_dict(
        {
            "mean": 180.0,
            "median": 178.5,
            "min": 150.0,
            "max": 220.0,
            "std_dev": 25.0,
            "range": 70.0,
            "percentage_voiced": 0.85,
            "std_dev_semitones": 3.2,
        }
    )

    assert pitch.p5_hz is None
    assert pitch.p25_hz is None
    assert pitch.p75_hz is None
    assert pitch.p95_hz is None
    assert pitch.iqr_hz is None
    assert pitch.pitch_dynamism_quotient is None


def test_pitch_result_to_dict_omits_unset_percentile_fields():
    """Only populated percentile/PDQ fields should serialize."""
    pitch = PitchResult(
        mean=180.0,
        median=178.5,
        min=150.0,
        max=220.0,
        std_dev=25.0,
        range=70.0,
        percentage_voiced=0.85,
    )

    data = pitch.to_dict()
    for key in ("p5_hz", "p25_hz", "p75_hz", "p95_hz", "iqr_hz", "pitch_dynamism_quotient"):
        assert key not in data


def test_analysis_result_from_dict_defaults_missing_spectral_tilt_to_none():
    result = AnalysisResult.from_dict(
        {
            "audio_info": {
                "duration_seconds": 5.0,
                "sample_rate": 44100,
                "num_channels": 1,
                "file_path": "/tmp/test.wav",
            },
            "pitch": {
                "mean": 180.0,
                "median": 178.5,
                "min": 150.0,
                "max": 220.0,
                "std_dev": 25.0,
                "range": 70.0,
                "percentage_voiced": 0.85,
            },
            "formants": {
                "available_modes": [],
            },
            "harmonicity": {"mean_hnr_db": 22.5},
            "timestamp": "2025-01-01T00:00:00+00:00",
        }
    )

    assert result.spectral_tilt is None
    assert result.intensity is None
    assert result.voice_quality is None


def test_voice_quality_round_trip_with_partial_fields() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=None,
        h1_a3_db=2.7,
        preferred_metric="h1_a3",
    )

    data = original.to_dict()

    assert "corrected_h1_h2_db" not in data

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_round_trip_with_high_f0_suppression_flag() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        raw_h1_h2_suppressed_at_high_f0=True,
    )

    data = original.to_dict()

    assert data["raw_h1_h2_suppressed_at_high_f0"] is True

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_round_trip_with_correction_failed_flag() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        preferred_metric="raw_h1_h2",
        correction_failed=True,
    )

    data = original.to_dict()

    assert data["correction_failed"] is True

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_correction_failed_defaults_false_when_omitted() -> None:
    restored = VoiceQualityResult.from_dict({"raw_h1_h2_db": 4.8, "preferred_metric": "raw_h1_h2"})

    assert restored.correction_failed is False


def test_voice_quality_from_dict_sanitizes_unknown_preferred_metric(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.WARNING):
        result = VoiceQualityResult.from_dict({"raw_h1_h2_db": 4.8, "preferred_metric": "bogus"})

    assert result.preferred_metric is None
    assert result.raw_h1_h2_db == 4.8
    assert "unrecognised preferred_metric" in caplog.text


@pytest.mark.parametrize(
    ("metric", "field_name"),
    [
        ("residual_h1", "residual_h1_db"),
        ("h1_a3", "h1_a3_db"),
        ("corrected_h1_h2", "corrected_h1_h2_db"),
        ("raw_h1_h2", "raw_h1_h2_db"),
    ],
)
def test_voice_quality_from_dict_downgrades_preferred_metric_when_backing_nan(
    metric: str,
    field_name: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    payload = {field_name: float("nan"), "preferred_metric": metric}
    with caplog.at_level(logging.WARNING):
        result = VoiceQualityResult.from_dict(payload)

    assert result.preferred_metric is None
    assert getattr(result, field_name) is None
    assert "no backing value" in caplog.text


def test_analysis_result_derived_legacy_alias_from_voice_quality_when_missing() -> None:
    result = AnalysisResult(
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
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
        voice_quality=VoiceQualityResult(raw_h1_h2_db=4.8),
    )

    data = result.to_dict()

    assert result.spectral_tilt == 4.8
    assert data["spectral_tilt"] == 4.8
    assert data["voice_quality"] == {"raw_h1_h2_db": 4.8}


def test_voice_quality_preferred_value_uses_expected_fallback_order() -> None:
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
        ).preferred_value()
        == 2.7
    )
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=None,
        ).preferred_value()
        == 3.9
    )
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=None,
            h1_a3_db=None,
        ).preferred_value()
        == 4.8
    )
    assert VoiceQualityResult().preferred_value() is None


def test_voice_quality_preferred_value_returns_none_when_high_f0_suppressed() -> None:
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ).preferred_value()
        is None
    )


def test_voice_quality_preferred_value_dispatches_on_explicit_preferred_metric() -> None:
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            preferred_metric="h1_a3",
        ).preferred_value()
        == 2.7
    )
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            preferred_metric="corrected_h1_h2",
        ).preferred_value()
        == 3.9
    )
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
        ).preferred_value()
        == 4.8
    )


@pytest.mark.parametrize(
    "field_name",
    [
        "raw_h1_h2_db",
        "corrected_h1_h2_db",
        "h1_a3_db",
        "cpps_db",
        "jitter_local_percent",
        "shimmer_local_percent",
        "alpha_ratio_db",
        "hammarberg_index_db",
        "spectral_slope_db_per_oct",
    ],
)
@pytest.mark.parametrize("bad_value", [float("nan"), float("inf"), float("-inf")])
def test_voice_quality_result_rejects_non_finite_metric(field_name: str, bad_value: float) -> None:
    with pytest.raises(ValueError, match="must be finite"):
        VoiceQualityResult(**{field_name: bad_value})


def test_voice_quality_result_rejects_bogus_preferred_metric() -> None:
    with pytest.raises(ValueError, match="preferred_metric must be one of"):
        VoiceQualityResult(raw_h1_h2_db=4.0, preferred_metric="garbage")


def test_voice_quality_result_rejects_preferred_metric_naming_none_field() -> None:
    with pytest.raises(ValueError, match="that field is None"):
        VoiceQualityResult(raw_h1_h2_db=4.0, preferred_metric="h1_a3")


def test_voice_quality_result_rejects_preferred_metric_when_suppressed() -> None:
    with pytest.raises(ValueError, match="suppressed at high F0"):
        VoiceQualityResult(
            raw_h1_h2_db=4.0,
            preferred_metric="raw_h1_h2",
            raw_h1_h2_suppressed_at_high_f0=True,
        )


# ── Residual H1* model tests ────────────────────────────────────────────


def test_voice_quality_round_trip_with_residual_h1_db() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=3.9,
        h1_a3_db=2.7,
        residual_h1_db=1.3,
        preferred_metric="residual_h1",
    )

    data = original.to_dict()
    assert data["residual_h1_db"] == 1.3

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_preferred_value_ladder_with_residual_h1() -> None:
    # Residual H1* is descriptive only, even in legacy preferred payloads
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            residual_h1_db=1.3,
        ).preferred_value()
        == 2.7
    )
    # When residual is None, falls through to h1_a3
    assert (
        VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            residual_h1_db=None,
        ).preferred_value()
        == 2.7
    )


def test_voice_quality_preferred_value_dispatches_on_residual_h1() -> None:
    assert (
        VoiceQualityResult(
            residual_h1_db=1.3,
            h1_a3_db=2.7,
            preferred_metric="residual_h1",
        ).preferred_value()
        == 2.7
    )


def test_voice_quality_from_dict_backward_compat_without_residual() -> None:
    """Old payloads without residual_h1_db deserialize cleanly."""
    data = {"raw_h1_h2_db": 4.8, "h1_a3_db": 2.7, "preferred_metric": "h1_a3"}
    result = VoiceQualityResult.from_dict(data)

    assert result.residual_h1_db is None
    assert result.preferred_metric == "h1_a3"
    assert result.preferred_value() == 2.7


def test_voice_quality_result_rejects_non_finite_residual_h1_db() -> None:
    with pytest.raises(ValueError, match="must be finite"):
        VoiceQualityResult(residual_h1_db=float("nan"))


def test_voice_quality_result_rejects_preferred_residual_h1_when_field_none() -> None:
    with pytest.raises(ValueError, match="that field is None"):
        VoiceQualityResult(h1_a3_db=2.7, preferred_metric="residual_h1")


# ── CPPS model tests ──────────────────────────────────────────────────


def test_voice_quality_round_trip_with_cpps_db() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        cpps_db=15.2,
        preferred_metric="raw_h1_h2",
    )

    data = original.to_dict()
    assert data["cpps_db"] == 15.2

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_from_dict_backward_compat_without_cpps() -> None:
    """Old payloads without cpps_db deserialize cleanly."""
    data = {"raw_h1_h2_db": 4.8, "preferred_metric": "raw_h1_h2"}
    result = VoiceQualityResult.from_dict(data)

    assert result.cpps_db is None
    assert result.preferred_metric == "raw_h1_h2"


def test_voice_quality_result_rejects_non_finite_cpps_db() -> None:
    with pytest.raises(ValueError, match="must be finite"):
        VoiceQualityResult(cpps_db=float("nan"))


def test_voice_quality_cpps_does_not_affect_preferred_metric_ladder() -> None:
    """CPPS is a parallel clarity dimension and must not change preferred_value()."""
    result = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        h1_a3_db=2.7,
        cpps_db=15.2,
        preferred_metric="h1_a3",
    )

    assert result.preferred_value() == 2.7
    assert result.cpps_db == 15.2


# ── Perturbation measure model tests ─────────────────────────────────


def test_voice_quality_round_trip_with_perturbation_measures() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        jitter_local_percent=0.42,
        shimmer_local_percent=3.25,
        preferred_metric="raw_h1_h2",
    )

    data = original.to_dict()
    assert data["jitter_local_percent"] == 0.42
    assert data["shimmer_local_percent"] == 3.25

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_from_dict_backward_compat_without_perturbation() -> None:
    data = {"raw_h1_h2_db": 4.8, "preferred_metric": "raw_h1_h2"}
    result = VoiceQualityResult.from_dict(data)

    assert result.jitter_local_percent is None
    assert result.shimmer_local_percent is None


def test_voice_quality_perturbation_does_not_affect_preferred_metric_ladder() -> None:
    result = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        h1_a3_db=2.7,
        jitter_local_percent=0.42,
        shimmer_local_percent=3.25,
        preferred_metric="h1_a3",
    )

    assert result.preferred_value() == 2.7
    assert result.jitter_local_percent == 0.42
    assert result.shimmer_local_percent == 3.25


@pytest.mark.parametrize(
    "field_name",
    ["jitter_local_percent", "shimmer_local_percent"],
)
def test_voice_quality_result_rejects_negative_perturbation(field_name: str) -> None:
    with pytest.raises(ValueError, match="must be non-negative"):
        VoiceQualityResult(**{field_name: -0.1})


# ── LTAS-derived measure model tests ─────────────────────────────────


def test_voice_quality_round_trip_with_ltas_measures() -> None:
    original = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        alpha_ratio_db=-12.4,
        hammarberg_index_db=18.7,
        spectral_slope_db_per_oct=-7.3,
        preferred_metric="raw_h1_h2",
    )

    data = original.to_dict()
    assert data["alpha_ratio_db"] == -12.4
    assert data["hammarberg_index_db"] == 18.7
    assert data["spectral_slope_db_per_oct"] == -7.3

    restored = VoiceQualityResult.from_dict(data)
    assert restored == original


def test_voice_quality_to_dict_omits_ltas_fields_when_none() -> None:
    """Match cpps_db convention: optional fields are absent from to_dict
    output entirely when None, rather than serialising as null."""
    payload = VoiceQualityResult(raw_h1_h2_db=4.8, preferred_metric="raw_h1_h2").to_dict()

    assert "alpha_ratio_db" not in payload
    assert "hammarberg_index_db" not in payload
    assert "spectral_slope_db_per_oct" not in payload


def test_voice_quality_from_dict_backward_compat_without_ltas_fields() -> None:
    """Old payloads without LTAS keys deserialize with the fields as None."""
    data = {"raw_h1_h2_db": 4.8, "preferred_metric": "raw_h1_h2"}
    result = VoiceQualityResult.from_dict(data)

    assert result.alpha_ratio_db is None
    assert result.hammarberg_index_db is None
    assert result.spectral_slope_db_per_oct is None


def test_voice_quality_ltas_does_not_affect_preferred_metric_ladder() -> None:
    """LTAS scalars are descriptive complements; they must not change preferred_value()."""
    result = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        h1_a3_db=2.7,
        alpha_ratio_db=-12.4,
        hammarberg_index_db=18.7,
        spectral_slope_db_per_oct=-7.3,
        preferred_metric="h1_a3",
    )

    assert result.preferred_value() == 2.7
    assert result.alpha_ratio_db == -12.4
    assert result.hammarberg_index_db == 18.7
    assert result.spectral_slope_db_per_oct == -7.3


def test_analysis_result_from_dict_builds_voice_quality_from_legacy_spectral_tilt() -> None:
    result = AnalysisResult.from_dict(
        {
            "audio_info": {
                "duration_seconds": 5.0,
                "sample_rate": 44100,
                "num_channels": 1,
                "file_path": "/tmp/test.wav",
            },
            "pitch": {
                "mean": 170.0,
                "median": 170.0,
                "min": 150.0,
                "max": 220.0,
                "std_dev": 25.0,
                "range": 70.0,
                "percentage_voiced": 0.85,
            },
            "formants": {
                "available_modes": [],
            },
            "harmonicity": {"mean_hnr_db": 22.5},
            "spectral_tilt": 4.8,
            "timestamp": "2025-01-01T00:00:00+00:00",
        }
    )

    assert result.spectral_tilt == 4.8
    assert result.voice_quality == VoiceQualityResult(
        raw_h1_h2_db=4.8, preferred_metric="raw_h1_h2"
    )


def test_analysis_result_from_dict_suppresses_legacy_spectral_tilt_above_high_f0(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Legacy spectral_tilt payloads at F0 > 175 Hz must not bypass suppression.

    This is the deserialization mirror of the analyzer-side suppression rule:
    an old on-disk payload where spectral_tilt was populated at pitch > 175 Hz
    must be rebuilt with raw_h1_h2_suppressed_at_high_f0=True rather than
    being silently re-promoted to preferred_metric="raw_h1_h2".
    """
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        result = AnalysisResult.from_dict(
            {
                "audio_info": {
                    "duration_seconds": 5.0,
                    "sample_rate": 44100,
                    "num_channels": 1,
                    "file_path": "/tmp/test.wav",
                },
                "pitch": {
                    "mean": 180.0,
                    "median": 190.0,
                    "min": 150.0,
                    "max": 220.0,
                    "std_dev": 25.0,
                    "range": 70.0,
                    "percentage_voiced": 0.85,
                },
                "formants": {"available_modes": []},
                "harmonicity": {"mean_hnr_db": 22.5},
                "spectral_tilt": 4.8,
                "timestamp": "2025-01-01T00:00:00+00:00",
            }
        )

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.voice_quality.preferred_metric is None
    # Post-init nulls the legacy field under suppression, matching the
    # analyzer-side behavior.
    assert result.spectral_tilt is None
    assert any("exceeds the high-F0 suppression threshold" in rec.message for rec in caplog.records)


def _legacy_spectral_tilt_payload(median: object) -> dict:
    """Legacy on-disk payload shape with a configurable pitch median field."""
    return {
        "audio_info": {
            "duration_seconds": 5.0,
            "sample_rate": 44100,
            "num_channels": 1,
            "file_path": "/tmp/test.wav",
        },
        "pitch": {
            "mean": 180.0,
            "median": median,
            "min": 150.0,
            "max": 220.0,
            "std_dev": 25.0,
            "range": 70.0,
            "percentage_voiced": 0.85,
        },
        "formants": {"available_modes": []},
        "harmonicity": {"mean_hnr_db": 22.5},
        "spectral_tilt": 4.8,
        "timestamp": "2025-01-01T00:00:00+00:00",
    }


def test_analysis_result_from_dict_legacy_spectral_tilt_at_exactly_175_hz() -> None:
    """175.0 Hz is NOT above the threshold; legacy payload promotes normally."""
    result = AnalysisResult.from_dict(_legacy_spectral_tilt_payload(175.0))

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.preferred_metric == "raw_h1_h2"
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is False
    assert result.spectral_tilt == 4.8


def test_analysis_result_from_dict_legacy_spectral_tilt_just_above_175_hz() -> None:
    """175.1 Hz is above the threshold; legacy payload must be suppressed."""
    result = AnalysisResult.from_dict(_legacy_spectral_tilt_payload(175.1))

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.voice_quality.preferred_metric is None
    assert result.spectral_tilt is None


@pytest.mark.parametrize(
    "median",
    [None, "abc", float("inf"), float("nan")],
    ids=["none", "string", "infinity", "nan"],
)
def test_analysis_result_from_dict_legacy_spectral_tilt_tolerates_bad_median(
    median: object,
) -> None:
    """Unparseable median must not crash rehydration; treat as not-suppressed."""
    result = AnalysisResult.from_dict(_legacy_spectral_tilt_payload(median))

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.preferred_metric == "raw_h1_h2"
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is False


def test_voice_quality_from_dict_degrades_when_suppressed_with_preferred_metric(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Corrupt payload with both flags must degrade gracefully, not crash.

    __post_init__ raises ValueError when raw_h1_h2_suppressed_at_high_f0=True
    and preferred_metric is also set. `from_dict` mirrors the check as a
    degradation so a single corrupt history entry cannot take down
    `history` or `compare`.
    """
    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        vq = VoiceQualityResult.from_dict(
            {
                "raw_h1_h2_db": 4.8,
                "preferred_metric": "raw_h1_h2",
                "raw_h1_h2_suppressed_at_high_f0": True,
            }
        )

    assert vq.raw_h1_h2_db == 4.8
    assert vq.raw_h1_h2_suppressed_at_high_f0 is True
    assert vq.preferred_metric is None
    assert any("suppression wins" in rec.message for rec in caplog.records)


def test_analysis_result_from_dict_tolerates_corrupt_voice_quality_payload(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A corrupt voice_quality payload must not raise through AnalysisResult.from_dict."""
    payload = _legacy_spectral_tilt_payload(170.0)
    # Replace the legacy spectral_tilt path with a structured voice_quality
    # payload in the corrupt (suppressed + preferred_metric) shape.
    del payload["spectral_tilt"]
    payload["voice_quality"] = {
        "raw_h1_h2_db": 4.8,
        "preferred_metric": "raw_h1_h2",
        "raw_h1_h2_suppressed_at_high_f0": True,
    }

    with caplog.at_level(logging.WARNING, logger="vocal_analyzer.models.results"):
        result = AnalysisResult.from_dict(payload)

    assert result.voice_quality is not None
    assert result.voice_quality.raw_h1_h2_suppressed_at_high_f0 is True
    assert result.voice_quality.preferred_metric is None


def test_analysis_result_backfill_sets_preferred_metric_when_missing() -> None:
    result = AnalysisResult(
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
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
        voice_quality=VoiceQualityResult(corrected_h1_h2_db=3.6),
        spectral_tilt=4.8,
    )

    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.preferred_metric == "raw_h1_h2"
    assert result.voice_quality.corrected_h1_h2_db == 3.6


def test_analysis_result_backfill_preserves_existing_preferred_metric() -> None:
    result = AnalysisResult(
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
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.5),
        voice_quality=VoiceQualityResult(
            corrected_h1_h2_db=3.6,
            preferred_metric="corrected_h1_h2",
        ),
        spectral_tilt=4.8,
    )

    assert result.voice_quality.raw_h1_h2_db == 4.8
    assert result.voice_quality.preferred_metric == "corrected_h1_h2"


def test_analysis_result_prefers_voice_quality_payload_over_legacy_alias() -> None:
    result = AnalysisResult.from_dict(
        {
            "audio_info": {
                "duration_seconds": 5.0,
                "sample_rate": 44100,
                "num_channels": 1,
                "file_path": "/tmp/test.wav",
            },
            "pitch": {
                "mean": 180.0,
                "median": 178.5,
                "min": 150.0,
                "max": 220.0,
                "std_dev": 25.0,
                "range": 70.0,
                "percentage_voiced": 0.85,
            },
            "formants": {
                "available_modes": [],
            },
            "harmonicity": {"mean_hnr_db": 22.5},
            "voice_quality": {
                "raw_h1_h2_db": 4.1,
                "corrected_h1_h2_db": 3.6,
                "preferred_metric": "corrected_h1_h2",
            },
            "spectral_tilt": 4.8,
            "timestamp": "2025-01-01T00:00:00+00:00",
        }
    )

    assert result.voice_quality == VoiceQualityResult(
        raw_h1_h2_db=4.1,
        corrected_h1_h2_db=3.6,
        preferred_metric="corrected_h1_h2",
    )
    assert result.spectral_tilt == 4.8


def test_deserialize_optional_positive_normalizes_sentinels() -> None:
    assert _deserialize_optional_positive(None) is None
    assert _deserialize_optional_positive(0.0) is None
    assert _deserialize_optional_positive(-5.0) is None
    assert _deserialize_optional_positive(5250.0) == 5250.0


def test_deserialize_optional_finite_normalizes_non_finite_values() -> None:
    assert _deserialize_optional_finite(None) is None
    assert _deserialize_optional_finite(float("nan")) is None
    assert _deserialize_optional_finite(float("inf")) is None
    assert _deserialize_optional_finite(float("-inf")) is None
    assert _deserialize_optional_finite(-2.5) == -2.5


@pytest.mark.parametrize("mean_db", [float("nan"), float("inf"), float("-inf")])
def test_intensity_result_rejects_non_finite_mean_db(mean_db: float) -> None:
    with pytest.raises(ValueError, match="mean_db must be finite"):
        IntensityResult(mean_db=mean_db)


@pytest.mark.parametrize("spectral_tilt", [float("nan"), float("inf"), float("-inf")])
def test_analysis_result_rejects_non_finite_spectral_tilt(spectral_tilt: float) -> None:
    with pytest.raises(ValueError, match="spectral_tilt must be finite"):
        AnalysisResult(
            audio_info=AudioInfo(
                duration_seconds=1.0,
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
                std_dev_semitones=3.2,
            ),
            formants=FormantResult(),
            harmonicity=HarmonicityResult(mean_hnr_db=22.5),
            spectral_tilt=spectral_tilt,
        )


def test_formant_result_per_vowel_only_round_trip_uses_aggregate_flat_keys():
    original = FormantResult(
        per_vowel=PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=520.0,
                f2_median=1710.0,
                f3_median=2830.0,
            ),
        ),
    )

    data = original.to_dict()

    assert data["available_modes"] == ["per_vowel"]
    assert data["f1_median"] == 520.0
    assert data["f2_median"] == 1710.0
    assert data["f3_median"] == 2830.0
    assert "num_voiced_frames" not in data
    assert "f4_median" not in data
    assert "formant_ceiling_hz" not in data

    restored = FormantResult.from_dict(data)
    assert restored.whole_recording is None
    assert restored.per_vowel is not None
    assert restored.f1_median == 520.0
    assert restored.f2_median == 1710.0
    assert restored.f3_median == 2830.0
    assert restored.num_voiced_frames == 0


def test_formant_result_accessors_fall_back_to_per_vowel_aggregate():
    result = FormantResult(
        per_vowel=PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=510.0,
                f2_median=1680.0,
                f3_median=2810.0,
            ),
        ),
    )

    assert result.f1_median == 510.0
    assert result.f2_median == 1680.0
    assert result.f3_median == 2810.0
    assert result.num_voiced_frames == 0


def test_formant_result_per_vowel_missing_f3_round_trip_uses_none():
    original = FormantResult(
        per_vowel=PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=510.0,
                f2_median=1680.0,
                f3_median=None,
            ),
            vowel_segments=[
                VowelSegment(
                    start_time=0.1,
                    end_time=0.2,
                    duration=0.1,
                    f1=500.0,
                    f2=1675.0,
                    f3=None,
                    stability_score=0.9,
                    vowel_class="open",
                ),
            ],
            vowel_summaries=[
                VowelClassSummary(
                    vowel_class="open",
                    count=1,
                    f1_median=500.0,
                    f2_median=1675.0,
                    f3_median=None,
                    f1_std=0.0,
                    f2_std=0.0,
                ),
            ],
        ),
    )

    data = original.to_dict()

    assert data["f3_median"] is None
    assert data["per_vowel"]["aggregate"]["f3_median"] is None
    assert data["per_vowel"]["vowel_segments"][0]["f3"] is None
    assert data["per_vowel"]["vowel_summaries"][0]["f3_median"] is None

    restored = FormantResult.from_dict(data)

    assert restored.f3_median is None
    assert restored.vowel_segments[0].f3 is None
    assert restored.vowel_summaries[0].f3_median is None


def test_empty_formant_result_round_trip():
    original = FormantResult()

    data = original.to_dict()
    restored = FormantResult.from_dict(data)

    assert data == {"available_modes": []}
    assert restored.whole_recording is None
    assert restored.per_vowel is None
    assert restored.available_modes == []


def test_formant_result_from_dict_supports_top_level_vowel_compatibility_payload():
    payload = {
        "f1_median": 515.0,
        "f2_median": 1720.0,
        "f3_median": 2840.0,
        "num_voiced_frames": 100,
        "vowel_segments": [
            VowelSegment(
                start_time=0.1,
                end_time=0.2,
                duration=0.1,
                f1=500.0,
                f2=1700.0,
                f3=2800.0,
                stability_score=0.9,
                vowel_class="open",
            ).to_dict(),
        ],
        "vowel_summaries": [
            VowelClassSummary(
                vowel_class="open",
                count=1,
                f1_median=500.0,
                f2_median=1700.0,
                f3_median=2800.0,
                f1_std=0.0,
                f2_std=0.0,
            ).to_dict(),
        ],
    }

    restored = FormantResult.from_dict(payload)

    assert restored.whole_recording is not None
    assert restored.whole_recording.f2_median == 1720.0
    assert restored.per_vowel is not None
    assert restored.vowel_segments[0].vowel_class == "open"
    assert restored.vowel_summaries[0].vowel_class == "open"


def test_formant_result_from_dict_normalizes_legacy_per_vowel_f3_sentinel():
    payload = {
        "available_modes": ["per_vowel"],
        "f1_median": 515.0,
        "f2_median": 1720.0,
        "f3_median": 0.0,
        "per_vowel": {
            "aggregate": {
                "f1_median": 515.0,
                "f2_median": 1720.0,
                "f3_median": 0.0,
            },
            "vowel_segments": [
                {
                    "start_time": 0.1,
                    "end_time": 0.2,
                    "duration": 0.1,
                    "f1": 500.0,
                    "f2": 1700.0,
                    "f3": 0.0,
                    "stability_score": 0.9,
                    "vowel_class": "open",
                },
            ],
            "vowel_summaries": [
                {
                    # Legacy saved sessions may still include this removed field.
                    "vowel_class": "open",
                    "count": 1,
                    "f1_median": 500.0,
                    "f2_median": 1700.0,
                    "f3_median": 0.0,
                    "f1_std": 0.0,
                    "f2_std": 0.0,
                    "classification": "feminine",
                },
            ],
        },
    }

    restored = FormantResult.from_dict(payload)

    assert restored.per_vowel is not None
    assert restored.f3_median is None
    assert restored.per_vowel.aggregate.f3_median is None
    assert restored.vowel_segments[0].f3 is None
    assert restored.vowel_summaries[0].f3_median is None


def test_formant_result_from_dict_supports_flat_per_vowel_payload_without_f3_key():
    payload = {
        "available_modes": ["per_vowel"],
        "f1_median": 515.0,
        "f2_median": 1720.0,
        "vowel_segments": [
            {
                "start_time": 0.1,
                "end_time": 0.2,
                "duration": 0.1,
                "f1": 500.0,
                "f2": 1700.0,
                "f3": None,
                "stability_score": 0.9,
                "vowel_class": "open",
            },
        ],
        "vowel_summaries": [
            {
                # Legacy saved sessions may still include this removed field.
                "vowel_class": "open",
                "count": 1,
                "f1_median": 500.0,
                "f2_median": 1700.0,
                "f3_median": None,
                "f1_std": 0.0,
                "f2_std": 0.0,
                "classification": "feminine",
            },
        ],
    }

    restored = FormantResult.from_dict(payload)

    assert restored.whole_recording is None
    assert restored.per_vowel is not None
    assert restored.per_vowel.aggregate.f1_median == 515.0
    assert restored.per_vowel.aggregate.f2_median == 1720.0
    assert restored.per_vowel.aggregate.f3_median is None


def test_vowel_class_summary_from_dict_ignores_legacy_classification_key() -> None:
    summary = VowelClassSummary.from_dict(
        {
            "vowel_class": "open",
            "count": 1,
            "f1_median": 500.0,
            "f2_median": 1700.0,
            "f3_median": 2800.0,
            "f1_std": 0.0,
            "f2_std": 0.0,
            "classification": "feminine",
        }
    )

    assert summary.vowel_class == "open"
    assert not hasattr(summary, "classification")


def test_formant_result_primary_aggregate_prefers_whole_recording() -> None:
    result = FormantResult(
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
    )

    aggregate = result.primary_aggregate()

    assert aggregate is not None
    assert aggregate.f1_median == 550.0
    assert aggregate.f2_median == 1650.0
    assert aggregate.f3_median == 2800.0


def test_formant_result_primary_aggregate_uses_per_vowel_when_needed() -> None:
    result = FormantResult(
        per_vowel=PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=510.0,
                f2_median=1680.0,
                f3_median=None,
            ),
        ),
    )

    aggregate = result.primary_aggregate()

    assert aggregate is not None
    assert aggregate.f1_median == 510.0
    assert aggregate.f2_median == 1680.0
    assert aggregate.f3_median is None


def test_formant_result_primary_source_reports_selected_mode() -> None:
    assert FormantResult().primary_source() == "unavailable"
    assert (
        FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=550.0,
                f2_median=1650.0,
                f3_median=2800.0,
                num_voiced_frames=100,
                f4_median=3600.0,
                formant_ceiling_hz=5250.0,
                formant_dispersion_hz=1125.0,
                vtl_cm=15.56,
            )
        ).primary_source()
        == "whole-recording"
    )
    assert (
        FormantResult(
            per_vowel=PerVowelFormantAnalysis(
                aggregate=FormantAggregate(
                    f1_median=510.0,
                    f2_median=1680.0,
                    f3_median=None,
                ),
            )
        ).primary_source()
        == "per-vowel"
    )


def test_formant_result_round_trip_preserves_optional_whole_recording_metadata() -> None:
    original = FormantResult(
        whole_recording=WholeRecordingFormantAnalysis(
            f1_median=550.0,
            f2_median=1650.0,
            f3_median=2800.0,
            num_voiced_frames=100,
            f4_median=3600.0,
            formant_ceiling_hz=5250.0,
            formant_dispersion_hz=1125.0,
            vtl_cm=15.56,
        ),
    )

    restored = FormantResult.from_dict(original.to_dict())

    assert restored.f4_median == 3600.0
    assert restored.formant_ceiling_hz == 5250.0
    assert restored.formant_dispersion_hz == 1125.0
    assert restored.vtl_cm == 15.56


def test_formant_result_from_dict_supports_flat_legacy_dispersion_fields() -> None:
    restored = FormantResult.from_dict(
        {
            "f1_median": 550.0,
            "f2_median": 1650.0,
            "f3_median": 2800.0,
            "num_voiced_frames": 100,
            "formant_dispersion_hz": 1125.0,
            "vtl_cm": 15.56,
        }
    )

    assert restored.whole_recording is not None
    assert restored.formant_dispersion_hz == 1125.0
    assert restored.vtl_cm == 15.56


def test_whole_recording_formants_require_dispersion_and_vtl_together() -> None:
    with pytest.raises(ValueError, match="present together or both omitted"):
        WholeRecordingFormantAnalysis(
            f1_median=550.0,
            f2_median=1650.0,
            f3_median=2800.0,
            num_voiced_frames=100,
            formant_dispersion_hz=1125.0,
            vtl_cm=None,
        )


def test_whole_recording_formants_reject_inconsistent_dispersion_and_vtl() -> None:
    with pytest.raises(ValueError, match="must match the value implied"):
        WholeRecordingFormantAnalysis(
            f1_median=550.0,
            f2_median=1650.0,
            f3_median=2800.0,
            num_voiced_frames=100,
            formant_dispersion_hz=1125.0,
            vtl_cm=17.0,
        )


def test_whole_recording_formants_reject_non_positive_optional_values() -> None:
    with pytest.raises(ValueError, match="must be positive"):
        WholeRecordingFormantAnalysis(
            f1_median=550.0,
            f2_median=1650.0,
            f3_median=2800.0,
            num_voiced_frames=100,
            f4_median=0.0,
        )


def test_whole_recording_formants_reject_implausibly_large_vtl() -> None:
    with pytest.raises(ValueError, match="must not exceed"):
        WholeRecordingFormantAnalysis(
            f1_median=550.0,
            f2_median=1650.0,
            f3_median=2800.0,
            num_voiced_frames=100,
            formant_dispersion_hz=1.0,
            vtl_cm=17500.0,
        )


def test_whole_recording_formants_from_dict_reject_implausibly_large_vtl() -> None:
    with pytest.raises(ValueError, match="must not exceed"):
        WholeRecordingFormantAnalysis.from_dict(
            {
                "f1_median": 550.0,
                "f2_median": 1650.0,
                "f3_median": 2800.0,
                "num_voiced_frames": 100,
                "formant_dispersion_hz": 1.0,
                "vtl_cm": 17500.0,
            }
        )


def test_vowel_segment_from_dict_rejects_invalid_vowel_class():
    with pytest.raises(ValueError, match="Unsupported vowel_class"):
        VowelSegment.from_dict(
            {
                "start_time": 0.1,
                "end_time": 0.2,
                "duration": 0.1,
                "f1": 500.0,
                "f2": 1700.0,
                "f3": 2800.0,
                "stability_score": 0.9,
                "vowel_class": "banana",
            }
        )


def test_vowel_segment_direct_constructor_rejects_invalid_vowel_class():
    with pytest.raises(ValueError, match="Unsupported vowel_class"):
        VowelSegment(
            start_time=0.1,
            end_time=0.2,
            duration=0.1,
            f1=500.0,
            f2=1700.0,
            f3=2800.0,
            stability_score=0.9,
            vowel_class="banana",  # type: ignore[arg-type]
        )


def test_vowel_class_literal_matches_allowed_names() -> None:
    assert set(get_args(VowelClassName)) == set(VALID_VOWEL_CLASS_NAMES)


def test_preferred_metric_literal_matches_valid_tuple() -> None:
    assert set(get_args(PreferredMetricName)) == set(VALID_PREFERRED_METRICS)


@pytest.mark.parametrize("version", ["2", {"corrected_h1_h2_db": "2"}])
def test_analysis_method_version_round_trip_and_legacy(version):
    original = _make_result()
    original.analysis_method_version = version
    payload = original.to_dict()
    assert AnalysisResult.from_dict(payload).analysis_method_version == version
    del payload["analysis_method_version"]
    assert AnalysisResult.from_dict(payload).analysis_method_version == "1"


def test_method_version_distinguishes_estimator_paths():
    from vocal_analyzer.engine.method_versions import method_version

    versions = {"formants.per_vowel.aggregate.f1_median": "2"}
    assert method_version(versions, "formants.per_vowel.aggregate.f1_median") == "2"
    assert method_version(versions, "formants.whole_recording.f1_median") == "1"
    assert method_version(versions, "f1_median") == "1"


@pytest.mark.parametrize("vtl_cm", [17500.0, 17.0])
def test_invalid_persisted_formants_degrade_with_warning(vtl_cm, caplog):
    result = FormantResult.from_dict({
        "whole_recording": {"f1_median": 500.0, "f2_median": 1500.0,
                            "f3_median": 2500.0, "num_voiced_frames": 12,
                            "formant_dispersion_hz": 1125.0, "vtl_cm": vtl_cm},
    })
    assert result.primary_source() == "unavailable"
    assert "Invalid stored formants" in caplog.text
    payload = _make_result().to_dict()
    payload["formants"]["whole_recording"]["vtl_cm"] = vtl_cm
    restored = AnalysisResult.from_dict(payload)
    assert restored.pitch.median == payload["pitch"]["median"]
    assert restored.formants.primary_source() == "unavailable"
