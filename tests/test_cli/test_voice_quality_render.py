"""Direct unit tests for the shared voice_quality_render_parts helper.

Both ``cli/display.py`` and ``cli/html_report.py`` consume the same helper
for the voice-quality detail row, so a gap here would let the two renderers
silently diverge. Earlier tests covered the helper only indirectly via full
render output; these tests pin the helper's contract one branch at a time.
"""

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
            "residual H1*",
            "1.3 dB",
        ),
        (
            VoiceQualityResult(h1_a3_db=2.7, preferred_metric="h1_a3"),
            "H1*-A3*",
            "2.7 dB",
        ),
        (
            VoiceQualityResult(
                corrected_h1_h2_db=3.9, preferred_metric="corrected_h1_h2"
            ),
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


def test_legacy_fallback_prefers_residual_h1_over_all_others() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=3.9,
        h1_a3_db=2.7,
        residual_h1_db=1.3,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=4.8)

    label, value, note = voice_quality_render_parts(result)

    assert label == "residual H1*"
    assert value == "1.3 dB"
    assert note is None


def test_legacy_fallback_prefers_h1_a3_over_corrected_and_raw() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        corrected_h1_h2_db=3.9,
        h1_a3_db=2.7,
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

def test_suppressed_high_f0_with_raw_value_emits_retained_note() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        raw_h1_h2_suppressed_at_high_f0=True,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=None, pitch_median=190.0)

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "no preferred metric above 175 Hz"
    assert note == "Raw H1-H2 retained at 4.8 dB for compatibility."


def test_suppressed_high_f0_without_raw_value_emits_bare_retained_note() -> None:
    vq = VoiceQualityResult(raw_h1_h2_suppressed_at_high_f0=True)
    result = _make_result(voice_quality=vq, spectral_tilt=None, pitch_median=190.0)

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "no preferred metric above 175 Hz"
    assert note == "Raw H1-H2 retained for compatibility."


# ── correction_failed note ─────────────────────────────────────────────

def test_correction_failed_on_happy_path_appends_note_only() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.2,
        preferred_metric="raw_h1_h2",
        correction_failed=True,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=4.2, pitch_median=150.0)

    label, value, note = voice_quality_render_parts(result)

    assert label == "raw H1-H2"
    assert value == "4.2 dB"
    assert note == (
        "Corrected H1-H2 / H1-A3 pipeline failed; showing raw H1-H2 fallback."
    )


def test_correction_failed_combined_with_suppression_concatenates_notes() -> None:
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.8,
        raw_h1_h2_suppressed_at_high_f0=True,
        correction_failed=True,
    )
    result = _make_result(voice_quality=vq, spectral_tilt=None, pitch_median=190.0)

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "no preferred metric above 175 Hz"
    assert note is not None
    assert "Raw H1-H2 retained at 4.8 dB for compatibility." in note
    # Under suppression no numeric value is shown, so the note must not claim a
    # raw fallback is being "shown" — the "also failed" phrasing describes the
    # pipeline outcome without contradicting the empty value column.
    assert "corrected H1-H2 / H1-A3 pipeline also failed" in note
    assert "showing raw H1-H2 fallback" not in note


# ── voice_quality=None branches ────────────────────────────────────────

def test_none_voice_quality_with_legacy_spectral_tilt_falls_back() -> None:
    result = _make_result(voice_quality=None, spectral_tilt=4.8)

    label, value, note = voice_quality_render_parts(result)

    assert label == "Spectral tilt (H1-H2)"
    assert value == "4.8 dB"
    assert note is None


def test_none_voice_quality_at_low_sample_rate_labels_skipped() -> None:
    result = _make_result(
        voice_quality=None, spectral_tilt=None, sample_rate=12_000
    )

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "skipped — sample rate below 16 kHz"
    assert note is None


def test_none_voice_quality_at_normal_sample_rate_labels_unavailable() -> None:
    result = _make_result(
        voice_quality=None, spectral_tilt=None, sample_rate=44_100
    )

    label, value, note = voice_quality_render_parts(result)

    assert label == "Voice quality"
    assert value == "unavailable"
    assert note is None


def test_low_sample_rate_boundary_exactly_16khz_uses_normal_fallthrough() -> None:
    """16 kHz is the minimum acceptable sample rate; only below should be 'skipped'."""
    result = _make_result(
        voice_quality=None, spectral_tilt=None, sample_rate=16_000
    )

    _, value, _ = voice_quality_render_parts(result)

    assert value == "unavailable"
