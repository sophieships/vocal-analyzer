"""Tests for the sibilant step of ``analyze_workspace``."""

import numpy as np
import parselmouth
import pytest

import vocal_analyzer.engine.sibilant_stage as sibilant_stage
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    analyze_sound,
    analyze_workspace,
    prepare_analysis_workspace,
)
from vocal_analyzer.engine.sibilant_stage import WordGatedSibilantOutcome
from vocal_analyzer.models.results import SibilantResult
from vocal_analyzer.models.timeline import PhoneSegment
from vocal_analyzer.models.transcription import TranscriptSegment


def test_analyze_workspace_prefers_phone_gated_sibilants_when_available(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")
    phone_result = SibilantResult(
        center_of_gravity_hz=6500.0,
        spread_hz=700.0,
        skewness=0.1,
        kurtosis=2.5,
        segment_count=3,
        total_duration_s=0.12,
        method="phone_gated",
    )

    def fake_phone_gated(*_args, **_kwargs):
        return WordGatedSibilantOutcome(phone_result, "ok")

    monkeypatch.setattr(
        sibilant_stage,
        "extract_sibilant_moments_phone_gated",
        fake_phone_gated,
    )

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[],
        aligned_phone_segments=[PhoneSegment(label="S", start=0.1, end=0.2)],
    )

    assert result.sibilants is phone_result
    assert result.metric_evidence["sibilants"].confidence == "high"
    assert result.metric_evidence["sibilants"].reasons == ("phone_gated",)


def test_analyze_workspace_empty_aligned_phones_falls_back_to_word_gated(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    def fail_phone_gated(*_args, **_kwargs):
        raise AssertionError("empty aligned_phone_segments should not dispatch")

    def fake_word_gated(*_args, **_kwargs):
        return WordGatedSibilantOutcome(None, "no_sibilant_words")

    monkeypatch.setattr(
        sibilant_stage,
        "extract_sibilant_moments_phone_gated",
        fail_phone_gated,
    )
    monkeypatch.setattr(
        sibilant_stage,
        "extract_sibilant_moments_word_gated",
        fake_word_gated,
    )

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[TranscriptSegment(text="cat", start=0.1, end=0.2)],
        aligned_phone_segments=[],
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].reasons == ("no_sibilant_words_in_transcript",)


def test_analyze_workspace_nonempty_aligned_phones_take_precedence(
    sine_200hz: parselmouth.Sound,
) -> None:
    config = AnalysisConfig(sibilant_method="word_gated")
    workspace = prepare_analysis_workspace(sine_200hz, config=config, file_path="test.wav")

    result = analyze_workspace(
        workspace,
        config=config,
        transcript_segments=[TranscriptSegment(text="see", start=0.1, end=0.2)],
        aligned_phone_segments=[PhoneSegment(label="AA", start=0.1, end=0.2)],
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].reasons == ("no_sibilant_phones_in_alignment",)


def test_analyze_sound_wires_default_sibilant_extraction(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured = {}
    expected = SibilantResult(
        center_of_gravity_hz=7200.0,
        spread_hz=900.0,
        skewness=0.1,
        kurtosis=2.5,
        segment_count=2,
        total_duration_s=0.2,
    )

    def fake_extract(sound, voiced_info, **_kwargs):
        captured["sample_rate"] = sound.sampling_frequency
        captured["voiced_count"] = len(voiced_info.voiced_times)
        return expected

    monkeypatch.setattr(sibilant_stage, "extract_sibilant_moments", fake_extract)

    result = analyze_sound(sine_200hz)

    assert result.sibilants == expected
    assert captured["voiced_count"] > 0


def test_analyze_sound_skips_sibilants_when_method_off(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_run(*_args, **_kwargs):
        raise AssertionError("sibilant extraction should be disabled")

    monkeypatch.setattr(sibilant_stage, "extract_sibilant_moments", should_not_run)

    result = analyze_sound(sine_200hz, config=AnalysisConfig(sibilant_method="off"))

    assert result.sibilants is None


def test_analyze_sound_word_gated_dispatches_when_transcript_present(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict = {}

    def fake_word_gated(sound, voiced_info, word_intervals, **_kwargs):
        captured["words"] = [seg.text for seg in word_intervals]
        return WordGatedSibilantOutcome(
            result=SibilantResult(
                center_of_gravity_hz=7200.0,
                spread_hz=900.0,
                skewness=0.1,
                kurtosis=2.5,
                segment_count=4,
                total_duration_s=0.3,
                method="word_gated",
            ),
            reason="ok",
        )

    monkeypatch.setattr(
        sibilant_stage,
        "extract_sibilant_moments_word_gated",
        fake_word_gated,
    )

    segments = [
        TranscriptSegment(text="sass", start=0.1, end=0.3),
        TranscriptSegment(text="cat", start=0.4, end=0.6),
    ]
    result = analyze_sound(
        sine_200hz,
        config=AnalysisConfig(sibilant_method="word_gated"),
        transcript_segments=segments,
    )

    assert captured["words"] == ["sass", "cat"]
    assert result.sibilants is not None
    assert result.sibilants.method == "word_gated"
    assert result.metric_evidence["sibilants"].confidence == "high"
    assert result.metric_evidence["sibilants"].reasons == ("word_gated",)


def test_analyze_sound_word_gated_without_transcript_is_unavailable(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def should_not_run(*_args, **_kwargs):
        raise AssertionError("word-gated extractor should not run without transcript")

    monkeypatch.setattr(
        sibilant_stage,
        "extract_sibilant_moments_word_gated",
        should_not_run,
    )

    result = analyze_sound(
        sine_200hz,
        config=AnalysisConfig(sibilant_method="word_gated"),
    )

    assert result.sibilants is None
    assert result.metric_evidence["sibilants"].confidence == "unavailable"
    assert result.metric_evidence["sibilants"].reasons == ("transcript_unavailable",)


def test_analyze_sound_skips_sibilants_below_sample_rate_guard(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_rate = 12_000
    t = np.arange(sample_rate * 2) / sample_rate
    sound = parselmouth.Sound(
        0.2 * np.sin(2 * np.pi * 200 * t),
        sampling_frequency=sample_rate,
    )

    def should_not_run(*_args, **_kwargs):
        raise AssertionError("low sample rate should skip sibilant extraction")

    monkeypatch.setattr(sibilant_stage, "extract_sibilant_moments", should_not_run)

    result = analyze_sound(sound, config=AnalysisConfig(preprocess=False))

    assert result.sibilants is None
