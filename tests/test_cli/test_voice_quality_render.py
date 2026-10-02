"""Tests for voice-quality metric selection and sample-rate boundaries."""

from __future__ import annotations

import pytest

from vocal_analyzer.cli._voice_quality_render import voice_quality_render_parts
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    PitchResult,
    VoiceQualityResult,
)


def _make_result(
    *,
    voice_quality: VoiceQualityResult | None,
    spectral_tilt: float | None,
    sample_rate: int = 44_100,
    pitch_median: float = 170.0,
) -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=sample_rate,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=pitch_median,
            median=pitch_median,
            min=pitch_median - 20,
            max=pitch_median + 20,
            std_dev=10.0,
            range=40.0,
            percentage_voiced=0.85,
        ),
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=20.0),
        voice_quality=voice_quality,
        spectral_tilt=spectral_tilt,
        timestamp="2026-04-06T00:00:00+00:00",
    )


# ── preferred_metric dispatch ───────────────────────────────────────────


@pytest.mark.parametrize(
    ("vq", "expected_label", "expected_value"),
    [
        (
            VoiceQualityResult(residual_h1_db=1.3, preferred_metric="residual_h1"),
            "Voice quality",
            "unavailable",
        ),
        (
            VoiceQualityResult(h1_a3_db=2.7, preferred_metric="h1_a3"),
            "H1*-A3*",
            "2.7 dB",
        ),
        (
            VoiceQualityResult(corrected_h1_h2_db=3.9, preferred_metric="corrected_h1_h2"),
            "corrected H1*-H2*",
            "3.9 dB",
        ),
        (
            VoiceQualityResult(raw_h1_h2_db=4.8, preferred_metric="raw_h1_h2"),
            "raw H1-H2",
            "4.8 dB",
        ),
    ],
)
def test_preferred_metric_dispatch(
    vq: VoiceQualityResult, expected_label: str, expected_value: str
) -> None:
    result = _make_result(voice_quality=vq, spectral_tilt=vq.raw_h1_h2_db)

    label, value, note = voice_quality_render_parts(result)

    assert label == expected_label
    assert value == expected_value
    assert note is None


# ── legacy fallback chain (preferred_metric=None) ──────────────────────


def test_legacy_fallback_ignores_residual_h1() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=3.9,
        h1_a3_db=2.7,
        residual_h1_db=1.3,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=4.8)

    label, value, note = voice_quality_render_parts(result)

    assert label == "H1*-A3*"
    assert value == "2.7 dB"
    assert note is None


def test_legacy_fallback_prefers_corrected_h1_h2_over_raw_when_h1_a3_missing() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=3.9,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=4.8)

    label, value, note = voice_quality_render_parts(result)

    assert label == "corrected H1*-H2*"
    assert value == "3.9 dB"
    assert note is None


def test_legacy_fallback_uses_raw_h1_h2_when_nothing_else_present() -> None:
    vq = VoiceQualityResult(raw_h1_h2_db=4.8)
    result = _make_result(voice_quality=vq, spectral_tilt=4.8)

    label, value, note = voice_quality_render_parts(result)

    assert label == "raw H1-H2"
    assert value == "4.8 dB"
    assert note is None


# ── high-F0 suppression ────────────────────────────────────────────────


def test_suppressed_high_f0_without_raw_value_emits_bare_retained_note() -> None:
    vq = VoiceQualityResult(raw_h1_h2_suppressed_at_high_f0=True)
    result = _make_result(voice_quality=vq, spectral_tilt=None, pitch_median=190.0)

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "no preferred metric above 175 Hz"
    assert note == "Raw H1-H2 retained for compatibility."


def test_low_sample_rate_boundary_exactly_16khz_uses_normal_fallthrough() -> None:
    """16 kHz is the minimum acceptable sample rate; only below should be 'skipped'."""
    result = _make_result(voice_quality=None, spectral_tilt=None, sample_rate=16_000)

    _, value, _ = voice_quality_render_parts(result)

    assert value == "unavailable"
