"""Display registry and presentation tests for saved ``resonance_scale``."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.resonance_scale import ResonanceScaleResult
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantResult,
    HarmonicityResult,
    MetricEvidence,
    PitchResult,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    MetricFamily,
    build_metric_displays,
)
from vocal_analyzer.summaries.presentation import headline_method_versions


def _base_result(
    *,
    resonance_scale: ResonanceScaleResult | None = None,
    evidence: MetricEvidence | None = None,
    method_versions: dict[str, str] | None = None,
) -> AnalysisResult:
    metric_evidence = {"resonance_scale": evidence} if evidence is not None else {}
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=8.0,
            sample_rate=48000,
            num_channels=1,
            file_path="take.wav",
        ),
        pitch=PitchResult(
            mean=180.0,
            median=178.0,
            min=140.0,
            max=220.0,
            std_dev=15.0,
            range=60.0,
            percentage_voiced=0.65,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0,
                f2_median=1600.0,
                f3_median=2750.0,
                f4_median=3800.0,
                formant_dispersion_hz=1100.0,
                vtl_cm=15.9,
                num_voiced_frames=400,
            )
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=16.0),
        resonance_scale=resonance_scale,
        metric_evidence=metric_evidence,
        analysis_method_version=method_versions or {"resonance_scale.scale": "2"},
    )


def test_measured_resonance_scale_appears_as_secondary_without_replacing_d4_default() -> None:
    result = _base_result(
        resonance_scale=ResonanceScaleResult(
            scale=1.062,
            interval_low=1.041,
            interval_high=1.083,
            voiced_s=5.8,
            fit_rms_db=3.4,
            template_variety=14.2,
        )
    )
    displays = {d.key: d for d in build_metric_displays(result)}

    assert displays["formant_dispersion"].is_family_default is True
    rs = displays["resonance_scale"]
    assert rs.family is MetricFamily.RESONANCE
    assert rs.is_family_default is False
    assert rs.category is MetricCategory.SECONDARY
    assert rs.label == "Resonance scale"
    assert rs.short_label == "Resonance scale"
    assert rs.value == pytest.approx(1.062)
    assert rs.unit == ""
    assert rs.formatted_value == "1.06\u00d7 (+6.2%)"
    assert rs.extras["interval_low"] == pytest.approx(1.041)
    assert rs.extras["interval_high"] == pytest.approx(1.083)
    assert rs.extras["voiced_s"] == pytest.approx(5.8)


@pytest.mark.parametrize(
    ("reason", "expected_phrase"),
    [
        ("sample_rate_below_16khz", "sample rate below 16 kHz"),
        ("too_few_voiced_frames", "under 3 seconds"),
        ("scale_out_of_range", "outside the estimator's shift range"),
        ("too_little_sound_variety", "sustained vowel"),
        ("competing_scale_minimum", "ambiguous spectral match"),
    ],
)
def test_withheld_resonance_scale_exposes_explicit_unavailable_note(
    reason: str, expected_phrase: str
) -> None:
    result = _base_result(
        resonance_scale=None,
        evidence=MetricEvidence(confidence="unavailable", reasons=(reason,)),
    )
    displays = {d.key: d for d in build_metric_displays(result)}

    rs = displays["resonance_scale"]
    assert rs.value is None
    assert rs.formatted_value == ""
    note = rs.extras.get("unavailable_note")
    assert isinstance(note, str)
    assert expected_phrase in note


def test_headline_method_versions_tracks_resonance_scale_version() -> None:
    assert headline_method_versions({"resonance_scale.scale": "2"})["resonance_scale"] == "2"
    assert headline_method_versions({"resonance_scale.scale": "1"})["resonance_scale"] == "1"
    assert headline_method_versions("1")["resonance_scale"] == "1"
