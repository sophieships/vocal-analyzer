"""Tests for the complement voice-quality measures ``analyze_workspace`` adds."""

from dataclasses import replace

import parselmouth
import pytest

import vocal_analyzer.engine.analyzer as analyzer_module
import vocal_analyzer.engine.voice_quality_complements as voice_quality_complements
from vocal_analyzer.engine.analyzer import (
    AnalysisConfig,
    AnalysisWorkspace,
    analyze_sound,
    analyze_workspace,
    prepare_analysis_workspace,
)


@pytest.fixture
def sine_200hz_workspace(sine_200hz: parselmouth.Sound) -> AnalysisWorkspace:
    return prepare_analysis_workspace(sine_200hz, config=AnalysisConfig())


def test_complements_keep_individual_failures_missing(sine_200hz_workspace, monkeypatch) -> None:
    workspace = replace(
        sine_200hz_workspace,
        pitch_result=replace(sine_200hz_workspace.pitch_result, median=0.0),
        pitch_frame_track=replace(
            sine_200hz_workspace.pitch_frame_track,
            frequencies_hz=sine_200hz_workspace.pitch_frame_track.frequencies_hz * 0,
        ),
    )
    monkeypatch.setattr(voice_quality_complements, "extract_cpps", lambda *_: None)
    result = analyze_workspace(workspace)
    quality = result.voice_quality
    assert quality is not None
    assert quality.cpps_db is None
    assert quality.jitter_local_percent is None
    assert quality.shimmer_local_percent is None
    assert quality.alpha_ratio_db is not None


def test_completely_unavailable_voice_quality_stays_missing(sine_200hz_workspace, monkeypatch):
    monkeypatch.setattr(
        analyzer_module, "extract_corrected_voice_quality", lambda *args, **kwargs: None
    )
    for name in ("extract_cpps", "extract_ltas_measures", "extract_perturbation_measures"):
        monkeypatch.setattr(voice_quality_complements, name, lambda *args, **kwargs: None)
    assert analyze_workspace(sine_200hz_workspace).voice_quality is None


def test_analyze_sound_leaves_ltas_fields_none_when_helper_returns_none(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If extract_ltas_measures fails, voice_quality keeps the LTAS fields
    as None and the rest of the result is unaffected."""
    monkeypatch.setattr(
        voice_quality_complements, "extract_ltas_measures", lambda *_args, **_kwargs: None
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.voice_quality is not None
    assert result.voice_quality.alpha_ratio_db is None
    assert result.voice_quality.hammarberg_index_db is None
    assert result.voice_quality.spectral_slope_db_per_oct is None
    # Other voice_quality fields still populated.
    assert result.voice_quality.raw_h1_h2_db is not None or (
        result.voice_quality.corrected_h1_h2_db is not None
    )


def test_analyze_sound_marks_perturbation_unavailable_when_helper_returns_none(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        voice_quality_complements, "extract_perturbation_measures", lambda *_args, **_kwargs: None
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.voice_quality is not None
    assert result.voice_quality.jitter_local_percent is None
    assert result.voice_quality.shimmer_local_percent is None
    assert "perturbation_unavailable" in result.metric_evidence["voice_quality"].reasons


def test_analyze_sound_omits_perturbation_reason_when_partial_value_exists(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from vocal_analyzer.engine.voice_quality import PerturbationMeasures

    monkeypatch.setattr(
        voice_quality_complements,
        "extract_perturbation_measures",
        lambda *_args, **_kwargs: PerturbationMeasures(
            jitter_local_percent=0.42,
            shimmer_local_percent=None,
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")

    assert result.voice_quality is not None
    assert result.voice_quality.jitter_local_percent == 0.42
    assert result.voice_quality.shimmer_local_percent is None
    assert "perturbation_unavailable" not in result.metric_evidence["voice_quality"].reasons


def test_analyze_sound_omits_ltas_unavailable_when_partial_ltas_populated(
    sine_200hz: parselmouth.Sound,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When LTAS extraction yields a slope but no alpha/Hammarberg
    (e.g., sample-rate-driven Nyquist clipping in the band helpers),
    the orchestrator must NOT add ltas_unavailable. The token only
    fires when all three fields end up None."""
    from vocal_analyzer.engine.voice_quality import LtasMeasures

    monkeypatch.setattr(
        voice_quality_complements,
        "extract_ltas_measures",
        lambda *_args, **_kwargs: LtasMeasures(
            alpha_ratio_db=None,
            hammarberg_index_db=None,
            spectral_slope_db_per_oct=-7.3,
        ),
    )
    result = analyze_sound(sine_200hz, file_path="test.wav")
    assert result.voice_quality is not None
    assert result.voice_quality.spectral_slope_db_per_oct == -7.3
    assert "ltas_unavailable" not in result.metric_evidence["voice_quality"].reasons
