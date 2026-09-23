"""Tests for the metric_registry single-source-of-truth builder."""

from __future__ import annotations

import pytest

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    MetricEvidence,
    PerVowelEvidence,
    PerVowelFormantAnalysis,
    PitchResult,
    SibilantResult,
    SpeakerSimilarityResult,
    VoiceQualityPerceptionResult,
    VoiceQualityResult,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    MetricDisplay,
    MetricFamily,
    build_evidence_status,
    build_evidence_status_catalog,
    build_metric_displays,
    evidence_status_for_metric,
    family_default_key,
    is_family_default,
    metric_display_to_dict,
    metric_family,
    metrics_by_category,
)


def _make_result(
    *,
    pitch_median: float = 170.0,
    pitch_std_semitones: float | None = 3.2,
    pitch_min: float = 140.0,
    pitch_max: float = 210.0,
    pitch_voiced: float = 0.85,
    hnr_db: float = 22.0,
    voice_quality: VoiceQualityResult | None = None,
    include_whole: bool = True,
    include_dispersion: bool = True,
    include_per_vowel: bool = False,
    include_percentile_stats: bool = False,
    per_vowel_evidence: PerVowelEvidence | None = None,
    measurement_warnings: list[str] | None = None,
    sample_rate: int = 44100,
    duration_seconds: float = 5.0,
    metric_evidence: dict[str, MetricEvidence] | None = None,
    sibilants: SibilantResult | None = None,
    voice_quality_perception: VoiceQualityPerceptionResult | None = None,
    speaker_similarity: SpeakerSimilarityResult | None = None,
) -> AnalysisResult:
    # Note: WholeRecordingFormantAnalysis enforces that formant_dispersion_hz
    # and vtl_cm are always both set or both None.
    whole = None
    if include_whole:
        whole = WholeRecordingFormantAnalysis(
            f1_median=500.0,
            f2_median=1600.0,
            f3_median=2800.0,
            num_voiced_frames=120,
            f4_median=3900.0,
            formant_dispersion_hz=1133.3 if include_dispersion else None,
            vtl_cm=15.44 if include_dispersion else None,
            formant_ceiling_hz=5000.0,
        )

    per_vowel = None
    if include_per_vowel:
        per_vowel = PerVowelFormantAnalysis(
            aggregate=FormantAggregate(f1_median=520.0, f2_median=1650.0, f3_median=2825.0),
            vowel_summaries=[],
            evidence=per_vowel_evidence,
        )

    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=duration_seconds,
            sample_rate=sample_rate,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=pitch_median,
            median=pitch_median,
            min=pitch_min,
            max=pitch_max,
            std_dev=30.0,
            range=pitch_max - pitch_min,
            percentage_voiced=pitch_voiced,
            std_dev_semitones=pitch_std_semitones,
            p5_hz=pitch_min if include_percentile_stats else None,
            p25_hz=(pitch_min + 10.0) if include_percentile_stats else None,
            p75_hz=(pitch_max - 10.0) if include_percentile_stats else None,
            p95_hz=pitch_max if include_percentile_stats else None,
            iqr_hz=((pitch_max - 10.0) - (pitch_min + 10.0) if include_percentile_stats else None),
            pitch_dynamism_quotient=(
                30.0 / pitch_median if include_percentile_stats and pitch_median > 0 else None
            ),
        ),
        formants=FormantResult(whole_recording=whole, per_vowel=per_vowel),
        harmonicity=HarmonicityResult(mean_hnr_db=hnr_db),
        voice_quality=voice_quality,
        sibilants=sibilants,
        voice_quality_perception=voice_quality_perception,
        speaker_similarity=speaker_similarity,
        measurement_warnings=measurement_warnings or [],
        metric_evidence=metric_evidence or {},
    )


def test_primary_metrics_include_f0_and_dispersion():
    result = _make_result()
    displays = build_metric_displays(result)

    primary = metrics_by_category(displays, MetricCategory.PRIMARY)
    keys = [m.key for m in primary]
    assert keys == ["f0", "formant_dispersion"]


def test_dispersion_label_frames_metric_as_resonance_proxy():
    result = _make_result()
    displays = build_metric_displays(result)
    dispersion = next(m for m in displays if m.key == "formant_dispersion")
    assert dispersion.label == "Resonance Proxy (Formant Dispersion)"
    assert "proxy" in dispersion.tooltip.lower()
    assert "less directly validated for perception" in dispersion.tooltip.lower()


def test_per_vowel_coverage_display_includes_evidence_extras():
    evidence = PerVowelEvidence(
        segment_count=5,
        vowel_class_count=2,
        mean_stability=0.82,
    )
    result = _make_result(
        include_per_vowel=True,
        per_vowel_evidence=evidence,
        duration_seconds=6.0,
    )
    displays = build_metric_displays(result)
    coverage = next(m for m in displays if m.key == "per_vowel_coverage")
    assert coverage.category is MetricCategory.DETAIL
    assert "5 segments / 2 classes" in coverage.formatted_value
    assert "stability 0.82" in coverage.formatted_value
    assert coverage.extras["segment_count"] == 5
    assert coverage.extras["vowel_class_count"] == 2
    assert coverage.extras["mean_stability"] == 0.82
    assert coverage.extras["language_model"] == "english_heuristic"
    assert coverage.extras.get("narrow_coverage") is True


def test_per_vowel_coverage_omitted_when_evidence_missing():
    result = _make_result(include_per_vowel=True)
    keys = {m.key for m in build_metric_displays(result)}
    assert "per_vowel_coverage" not in keys


def test_per_vowel_coverage_omits_narrow_flag_when_enough_classes():
    evidence = PerVowelEvidence(segment_count=12, vowel_class_count=4)
    result = _make_result(
        include_per_vowel=True,
        per_vowel_evidence=evidence,
        duration_seconds=6.0,
    )
    coverage = next(m for m in build_metric_displays(result) if m.key == "per_vowel_coverage")
    assert "narrow_coverage" not in coverage.extras


def test_f0_display_omits_extras_when_pitch_evidence_is_high():
    result = _make_result(metric_evidence={"pitch": MetricEvidence(confidence="high")})
    displays = build_metric_displays(result)
    f0 = next(m for m in displays if m.key == "f0")
    assert f0.extras == {"target_state": "in", "target_direction": "up"}


def test_resonance_display_carries_confidence_when_degraded():
    evidence = MetricEvidence(
        confidence="low",
        reasons=["high_f0_burg_instability", "low_snr"],
    )
    result = _make_result(metric_evidence={"resonance": evidence})
    displays = build_metric_displays(result)
    dispersion = next(m for m in displays if m.key == "formant_dispersion")
    assert dispersion.extras.get("confidence") == "low"
    assert dispersion.extras.get("confidence_reasons") == [
        "high_f0_burg_instability",
        "low_snr",
    ]


def test_voice_quality_display_preserves_variant_and_adds_confidence():
    evidence = MetricEvidence(confidence="low", reasons=["low_snr"])
    vq = VoiceQualityResult(raw_h1_h2_db=5.0, preferred_metric="raw_h1_h2")
    result = _make_result(voice_quality=vq, metric_evidence={"voice_quality": evidence})
    displays = build_metric_displays(result)
    vq_display = next(m for m in displays if m.key == "voice_quality")
    assert vq_display.extras.get("variant") == "Raw H1-H2"
    assert vq_display.extras.get("confidence") == "low"
    assert vq_display.extras.get("confidence_reasons") == ["low_snr"]


def test_metric_display_to_dict_passes_structured_extras_through():
    evidence = MetricEvidence(confidence="moderate", reasons=["low_snr"])
    result = _make_result(metric_evidence={"pitch": evidence})
    displays = build_metric_displays(result)
    f0 = next(m for m in displays if m.key == "f0")
    payload = metric_display_to_dict(f0)
    assert payload["extras"]["confidence"] == "moderate"
    assert payload["extras"]["confidence_reasons"] == ["low_snr"]
    assert payload["extras"]["evidence_status"]["tier"] == "externally anchored"


def test_metric_display_to_dict_adds_evidence_status_without_mutating_display():
    result = _make_result()
    f0 = next(m for m in build_metric_displays(result) if m.key == "f0")

    payload = metric_display_to_dict(f0)

    assert f0.extras == {"target_state": "in", "target_direction": "up"}
    assert payload["extras"]["evidence_status"]["label"] == "Externally anchored"


def test_evidence_status_catalog_exposes_tiers_and_boundary():
    catalog = build_evidence_status_catalog()

    assert catalog["schema_version"] == "metric-evidence-status-v1"
    assert "do not claim perceived gender" in catalog["validation_boundary"]
    assert set(catalog["tiers"]) == {
        "externally anchored",
        "externally validated perception",
        "continuity-tested",
        "descriptive only",
        "experimental",
    }
    by_key = {row["key"]: row for row in catalog["metrics"]}
    assert by_key["f0"]["tier"] == "externally anchored"
    assert by_key["voice_quality_perception"]["tier"] == ("externally validated perception")
    assert by_key["speaker_similarity"]["tier"] == "experimental"


def test_build_evidence_status_summarizes_current_result_metrics():
    result = _make_result()
    displays = build_metric_displays(result)

    status = build_evidence_status(displays)

    assert status["schema_version"] == "metric-evidence-status-v1"
    assert "do not claim perceived gender" in status["validation_boundary"]
    assert status["counts"]["externally anchored"] >= 4
    assert status["counts"]["continuity-tested"] >= 1
    keys = {row["key"] for row in status["metrics"]}
    assert {"f0", "formant_dispersion", "f1_median"} <= keys


def test_evidence_status_for_unknown_metric_is_absent():
    assert evidence_status_for_metric("warning_0") is None


def test_f0_tooltip_frames_metric_as_correlate_not_verdict():
    result = _make_result()
    displays = build_metric_displays(result)
    f0 = next(m for m in displays if m.key == "f0")
    assert "correlate" in f0.tooltip.lower()
    assert "verdict" in f0.tooltip.lower()


def test_primary_metric_classifications_use_published_ranges():
    result = _make_result(pitch_median=126.0)  # masculine
    displays = build_metric_displays(result)
    f0 = next(m for m in displays if m.key == "f0")
    assert f0.classification == "masculine"

    result_andro = _make_result(pitch_median=160.0)
    f0_andro = next(m for m in build_metric_displays(result_andro) if m.key == "f0")
    assert f0_andro.classification == "androgynous"

    result_fem = _make_result(pitch_median=200.0)
    f0_fem = next(m for m in build_metric_displays(result_fem) if m.key == "f0")
    assert f0_fem.classification == "feminine"


def test_dispersion_skipped_when_whole_recording_missing():
    result = _make_result(include_whole=False, include_per_vowel=True)
    displays = build_metric_displays(result)
    keys = {m.key for m in displays}
    assert "formant_dispersion" not in keys
    assert "vtl_cm" not in keys
    # F0 still present
    assert "f0" in keys


def test_dispersion_skipped_when_dispersion_value_missing():
    result = _make_result(include_dispersion=False)
    displays = build_metric_displays(result)
    keys = {m.key for m in displays}
    assert "formant_dispersion" not in keys


def test_secondary_metrics_include_expected_keys():
    result = _make_result()
    secondary = metrics_by_category(build_metric_displays(result), MetricCategory.SECONDARY)
    keys = {m.key for m in secondary}
    assert keys == {
        "pitch_expressiveness",
        "pitch_range",
        "percentage_voiced",
        "vtl_cm",
        "hnr_db",
    }


def test_secondary_metrics_drop_pitch_expressiveness_when_unavailable():
    result = _make_result(pitch_std_semitones=None)
    keys = {m.key for m in build_metric_displays(result)}
    assert "pitch_expressiveness" not in keys
    assert "pitch_range" in keys


def test_secondary_metrics_drop_vtl_when_dispersion_unavailable():
    # Dispersion and VTL travel together by model invariant.
    result = _make_result(include_dispersion=False)
    keys = {m.key for m in build_metric_displays(result)}
    assert "vtl_cm" not in keys
    assert "formant_dispersion" not in keys


def test_secondary_metrics_include_voice_quality_when_present():
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        corrected_h1_h2_db=5.0,
        h1_a3_db=32.4,
        preferred_metric="h1_a3",
        raw_h1_h2_suppressed_at_high_f0=False,
        correction_failed=False,
    )
    result = _make_result(voice_quality=vq)
    displays = build_metric_displays(result)
    vq_metric = next(m for m in displays if m.key == "voice_quality")
    assert vq_metric.value == pytest.approx(32.4)
    assert "H1*-A3*" in vq_metric.label
    assert vq_metric.formatted_value == "32.4 dB"


def test_voice_quality_perception_display_is_externally_validated_when_present():
    result = _make_result(
        voice_quality_perception=VoiceQualityPerceptionResult(
            severity=14.5,
            roughness=9.5,
            breathiness=4.5,
            strain=4.5,
            uncertainty_mae=6.2,
            model_name="pvqd-voice-quality",
            model_version="v1",
        )
    )

    display = next(
        metric
        for metric in build_metric_displays(result)
        if metric.key == "voice_quality_perception"
    )
    payload = metric_display_to_dict(display)

    assert display.formatted_value == "14.5 / 100; typical held-out error (MAE) on PVQD: 6.2"
    assert display.label == "Voice-quality perception (PVQD)"
    assert "not a perceived-gender score" in display.tooltip
    assert payload["extras"]["evidence_status"]["tier"] == ("externally validated perception")
    assert "not perceived gender" in payload["extras"]["validation_boundary"]


def test_voice_quality_tooltip_changes_at_high_f0():
    # At high F0 with h1_a3 still available, the metric is shown but the
    # tooltip warns the value is less reliable for gender discrimination.
    vq = VoiceQualityResult(
        raw_h1_h2_db=None,
        corrected_h1_h2_db=6.0,
        h1_a3_db=32.4,
        preferred_metric="h1_a3",
        raw_h1_h2_suppressed_at_high_f0=False,
        correction_failed=False,
    )
    result = _make_result(pitch_median=200.0, voice_quality=vq)  # > 175
    displays = build_metric_displays(result)
    vq_metric = next(m for m in displays if m.key == "voice_quality")
    assert "loses some gender-discrimination power" in vq_metric.tooltip


def test_voice_quality_omitted_when_suppressed_at_high_f0():
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.0,
        corrected_h1_h2_db=None,
        h1_a3_db=None,
        preferred_metric=None,
        raw_h1_h2_suppressed_at_high_f0=True,
        correction_failed=False,
    )
    result = _make_result(pitch_median=200.0, voice_quality=vq)
    keys = {m.key for m in build_metric_displays(result)}
    assert "voice_quality" not in keys


def test_voice_quality_omitted_when_no_value():
    result = _make_result(voice_quality=None)
    keys = {m.key for m in build_metric_displays(result)}
    assert "voice_quality" not in keys


def test_cpps_appears_as_secondary_when_present():
    vq = VoiceQualityResult(raw_h1_h2_db=4.5, cpps_db=15.2, preferred_metric="raw_h1_h2")
    result = _make_result(voice_quality=vq)
    displays = build_metric_displays(result)
    cpps = next(m for m in displays if m.key == "cpps_db")
    assert cpps.category is MetricCategory.SECONDARY
    assert cpps.value == pytest.approx(15.2)
    assert cpps.formatted_value == "15.2 dB"
    assert cpps.tooltip


def test_cpps_omitted_when_absent():
    vq = VoiceQualityResult(raw_h1_h2_db=4.5, preferred_metric="raw_h1_h2")
    result = _make_result(voice_quality=vq)
    keys = {m.key for m in build_metric_displays(result)}
    assert "cpps_db" not in keys


def test_cpps_omitted_when_voice_quality_none():
    result = _make_result(voice_quality=None)
    keys = {m.key for m in build_metric_displays(result)}
    assert "cpps_db" not in keys


# ── LTAS tiles ─────────────────────────────────────────────────────────


def test_ltas_tiles_appear_as_secondary_when_present():
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        alpha_ratio_db=-12.4,
        hammarberg_index_db=18.7,
        spectral_slope_db_per_oct=-7.3,
        preferred_metric="raw_h1_h2",
    )
    result = _make_result(voice_quality=vq)
    displays = build_metric_displays(result)
    by_key = {m.key: m for m in displays}

    alpha = by_key["alpha_ratio"]
    assert alpha.category is MetricCategory.SECONDARY
    assert alpha.value == pytest.approx(-12.4)
    assert alpha.formatted_value == "-12.4 dB"
    assert alpha.tooltip

    hammarberg = by_key["hammarberg_index"]
    assert hammarberg.category is MetricCategory.SECONDARY
    assert hammarberg.value == pytest.approx(18.7)
    assert hammarberg.formatted_value == "18.7 dB"

    slope = by_key["spectral_slope"]
    assert slope.category is MetricCategory.SECONDARY
    assert slope.value == pytest.approx(-7.3)
    assert slope.formatted_value == "-7.3 dB/oct"


@pytest.mark.parametrize(
    ("present_field", "expected_key"),
    [
        ("alpha_ratio_db", "alpha_ratio"),
        ("hammarberg_index_db", "hammarberg_index"),
        ("spectral_slope_db_per_oct", "spectral_slope"),
    ],
)
def test_ltas_tiles_independently_omitted_when_field_missing(present_field: str, expected_key: str):
    """Each LTAS tile is independently gated on its backing field; the
    other two tiles vanish when their fields are None. Covers the
    slope-only case that occurs at low sample rates where alpha and
    Hammarberg's high band exceed Nyquist."""
    fields: dict[str, float] = {present_field: 1.5}
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        preferred_metric="raw_h1_h2",
        **fields,  # type: ignore[arg-type]
    )
    result = _make_result(voice_quality=vq)
    keys = {m.key for m in build_metric_displays(result)}

    assert expected_key in keys
    other_keys = {"alpha_ratio", "hammarberg_index", "spectral_slope"} - {expected_key}
    assert keys.isdisjoint(other_keys)


def test_ltas_tiles_omitted_when_voice_quality_none():
    result = _make_result(voice_quality=None)
    keys = {m.key for m in build_metric_displays(result)}
    assert keys.isdisjoint({"alpha_ratio", "hammarberg_index", "spectral_slope"})


def test_ltas_tile_extras_omit_voice_quality_confidence_badge():
    """LTAS tiles intentionally do NOT inherit voice_quality confidence
    extras: H1-H2 / CPPS caveats (e.g. high_f0_suppression) describe
    H1-H2 quality, not LTAS-band readability. Mirrors the CPPS tile."""
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        alpha_ratio_db=-12.4,
        preferred_metric="raw_h1_h2",
    )
    result = _make_result(
        voice_quality=vq,
        metric_evidence={
            "voice_quality": MetricEvidence(confidence="low", reasons=("high_f0_suppression",))
        },
    )
    alpha = next(m for m in build_metric_displays(result) if m.key == "alpha_ratio")
    assert "confidence" not in alpha.extras
    assert "confidence_reasons" not in alpha.extras


# ── Perturbation tiles ─────────────────────────────────────────────────


def test_perturbation_tiles_appear_as_secondary_when_present():
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        jitter_local_percent=0.42,
        shimmer_local_percent=3.25,
        preferred_metric="raw_h1_h2",
    )
    result = _make_result(voice_quality=vq)
    displays = build_metric_displays(result)
    by_key = {m.key: m for m in displays}

    jitter = by_key["jitter_local"]
    assert jitter.category is MetricCategory.SECONDARY
    assert jitter.value == pytest.approx(0.42)
    assert jitter.formatted_value == "0.420%"
    assert jitter.tooltip

    shimmer = by_key["shimmer_local"]
    assert shimmer.category is MetricCategory.SECONDARY
    assert shimmer.value == pytest.approx(3.25)
    assert shimmer.formatted_value == "3.250%"
    assert shimmer.tooltip


@pytest.mark.parametrize(
    ("present_field", "expected_key"),
    [
        ("jitter_local_percent", "jitter_local"),
        ("shimmer_local_percent", "shimmer_local"),
    ],
)
def test_perturbation_tiles_independently_omitted_when_field_missing(
    present_field: str, expected_key: str
):
    fields: dict[str, float] = {present_field: 1.5}
    vq = VoiceQualityResult(
        raw_h1_h2_db=4.5,
        preferred_metric="raw_h1_h2",
        **fields,  # type: ignore[arg-type]
    )
    result = _make_result(voice_quality=vq)
    keys = {m.key for m in build_metric_displays(result)}

    assert expected_key in keys
    other_keys = {"jitter_local", "shimmer_local"} - {expected_key}
    assert keys.isdisjoint(other_keys)


def test_perturbation_tiles_omitted_when_voice_quality_none():
    result = _make_result(voice_quality=None)
    keys = {m.key for m in build_metric_displays(result)}
    assert keys.isdisjoint({"jitter_local", "shimmer_local"})


# ── Sibilant tiles ─────────────────────────────────────────────────────


def test_sibilant_cog_appears_as_secondary_when_present() -> None:
    result = _make_result(
        sibilants=SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
        ),
        metric_evidence={
            "sibilants": MetricEvidence(confidence="moderate", reasons=["heuristic_detector"])
        },
    )

    cog = next(m for m in build_metric_displays(result) if m.key == "sibilant_cog")

    assert cog.category is MetricCategory.SECONDARY
    assert cog.label == "Sibilant-Like Fricative CoG"
    assert cog.value == pytest.approx(7234.5)
    assert cog.formatted_value == "7234 Hz"
    assert cog.classification == ""
    assert cog.extras["method"] == "energy"
    assert cog.extras["segment_count"] == 4
    assert cog.extras["confidence"] == "moderate"
    assert cog.extras["confidence_reasons"] == ["heuristic_detector"]


def test_sibilant_moments_appear_as_detail_rows() -> None:
    result = _make_result(
        sibilants=SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
        )
    )

    details = metrics_by_category(build_metric_displays(result), MetricCategory.DETAIL)
    detail_map = {metric.key: metric for metric in details}

    assert detail_map["sibilant_spread"].formatted_value == "918 Hz"
    assert detail_map["sibilant_skewness"].formatted_value == "0.310"
    assert detail_map["sibilant_kurtosis"].formatted_value == "2.840"


def test_sibilant_displays_omitted_when_absent() -> None:
    keys = {metric.key for metric in build_metric_displays(_make_result())}

    assert "sibilant_cog" not in keys
    assert "sibilant_spread" not in keys
    assert "sibilant_skewness" not in keys
    assert "sibilant_kurtosis" not in keys


def test_detail_metrics_include_raw_formants():
    result = _make_result()
    detail = metrics_by_category(build_metric_displays(result), MetricCategory.DETAIL)
    keys = {m.key for m in detail}
    assert {"f1_median", "f2_median", "f3_median", "f4_median"} <= keys
    assert "duration_seconds" in keys
    assert "sample_rate" in keys


def test_detail_metrics_skip_formants_when_whole_recording_missing():
    result = _make_result(include_whole=False, include_per_vowel=True)
    detail = metrics_by_category(build_metric_displays(result), MetricCategory.DETAIL)
    keys = {m.key for m in detail}
    assert "f1_median" not in keys
    assert "duration_seconds" in keys  # still present


def test_warnings_appear_as_warning_category_entries():
    result = _make_result(
        measurement_warnings=["Low sample rate detected.", "High F0 source coupling."]
    )
    warnings = metrics_by_category(build_metric_displays(result), MetricCategory.WARNING)
    assert len(warnings) == 2
    assert warnings[0].formatted_value == "Low sample rate detected."
    assert warnings[1].formatted_value == "High F0 source coupling."


def test_metric_display_to_dict_round_trip_keys():
    result = _make_result()
    displays = build_metric_displays(result)
    serialized = [metric_display_to_dict(m) for m in displays]
    assert all(
        set(d.keys())
        == {
            "key",
            "label",
            "short_label",
            "category",
            "family",
            "is_family_default",
            "value",
            "unit",
            "formatted_value",
            "classification",
            "tooltip",
            "extras",
        }
        for d in serialized
    )
    # Category and family serialized as strings for JSON transport
    assert all(isinstance(d["category"], str) for d in serialized)
    assert all(isinstance(d["family"], str) for d in serialized)
    assert all(isinstance(d["is_family_default"], bool) for d in serialized)


def test_formatted_values_match_legacy_precision():
    result = _make_result(pitch_median=126.2)
    displays = build_metric_displays(result)
    f0 = next(m for m in displays if m.key == "f0")
    # The HTML/MD reports historically use 1 decimal place for F0
    assert f0.formatted_value == "126.2 Hz"

    pitch_range = next(m for m in displays if m.key == "pitch_range")
    # Range is shown as "min-max Hz" with no decimal places.
    assert pitch_range.formatted_value == "140-210 Hz"


# ── F0 distribution display ────────────────────────────────────────────────


def test_f0_distribution_absent_for_legacy_payload_without_percentiles():
    result = _make_result()
    keys = {m.key for m in build_metric_displays(result)}
    assert "f0_distribution" not in keys
    # pitch_range stays in the secondary tile grid on legacy payloads
    secondary = metrics_by_category(build_metric_displays(result), MetricCategory.SECONDARY)
    secondary_keys = {m.key for m in secondary}
    assert "pitch_range" in secondary_keys


def test_f0_distribution_appears_when_percentile_stats_are_populated():
    result = _make_result(
        pitch_median=170.0,
        pitch_min=140.0,
        pitch_max=210.0,
        include_percentile_stats=True,
    )
    displays = build_metric_displays(result)
    f0_distribution = next(m for m in displays if m.key == "f0_distribution")
    assert f0_distribution.category is MetricCategory.SECONDARY
    assert f0_distribution.value == pytest.approx(170.0)
    # Formatted as p5 / median / p95 Hz with an IQR hint.
    assert "140" in f0_distribution.formatted_value
    assert "170" in f0_distribution.formatted_value
    assert "210" in f0_distribution.formatted_value
    assert "IQR" in f0_distribution.formatted_value
    # Structured percentiles ride in extras for compact renderers.
    assert f0_distribution.extras["p5_hz"] == pytest.approx(140.0)
    assert f0_distribution.extras["p95_hz"] == pytest.approx(210.0)
    assert "iqr_hz" in f0_distribution.extras


def test_short_labels_derive_from_key():
    """Every display carries a compact label for bay cells; unmapped keys
    fall back to the full label so nothing renders blank."""
    displays = build_metric_displays(_make_result())
    by_key = {m.key: m for m in displays}
    assert by_key["f0"].short_label == "Median F0"
    assert by_key["formant_dispersion"].short_label == "Formant dispersion"
    assert all(m.short_label for m in displays)


def test_pitch_range_demoted_to_detail_when_f0_distribution_present():
    result = _make_result(include_percentile_stats=True)
    displays = build_metric_displays(result)
    pitch_range = next(m for m in displays if m.key == "pitch_range")
    assert pitch_range.category is MetricCategory.DETAIL


def test_pitch_dynamism_quotient_appears_when_populated():
    result = _make_result(include_percentile_stats=True)
    displays = build_metric_displays(result)
    pdq = next(m for m in displays if m.key == "pitch_dynamism_quotient")
    assert pdq.category is MetricCategory.SECONDARY
    assert pdq.formatted_value.count(".") == 1
    assert "scale-invariant" in pdq.tooltip.lower()


def test_tooltips_present_for_all_data_metrics():
    result = _make_result()
    displays = build_metric_displays(result)
    for metric in displays:
        if metric.category is MetricCategory.WARNING:
            continue
        assert metric.tooltip, f"Missing tooltip for {metric.key}"


def test_metric_display_is_immutable():
    from dataclasses import FrozenInstanceError

    display = MetricDisplay(
        key="x",
        label="X",
        category=MetricCategory.SECONDARY,
        value=1.0,
    )
    with pytest.raises(FrozenInstanceError):
        display.value = 2.0  # type: ignore[misc]


# --- Profile-aware classification ---------------------------------------------


def _classes_for(result: AnalysisResult) -> dict[str, str]:
    return {
        d.key: d.classification
        for d in build_metric_displays(result)
        if d.key in {"f0", "formant_dispersion"}
    }


def test_default_profile_classification_matches_legacy_feminine_reference():
    """Regression guard — without changing goal_profile, the result must
    classify exactly the same as before profile threading landed."""
    result = _make_result(pitch_median=200.0)
    classes = _classes_for(result)
    assert classes["f0"] == "feminine"
    # Fixture dispersion 1133.3 Hz falls in the androgynous band [1100, 1175)
    assert classes["formant_dispersion"] == "androgynous"


def test_masculine_reference_profile_renders_same_classifications_for_overlapping_bands():
    """All reference profiles share band data today — the user's
    selected profile changes which band is the *target*, not the
    classify result. Confirm the classification still reflects where
    the value actually falls."""
    result = _make_result(pitch_median=200.0)
    result.goal_profile = "masculine_reference"
    classes = _classes_for(result)
    assert classes["f0"] == "feminine"
    assert classes["formant_dispersion"] == "androgynous"


def test_tracking_only_profile_suppresses_classification_labels():
    result = _make_result(pitch_median=200.0)
    result.goal_profile = "custom_tracking_only"
    classes = _classes_for(result)
    assert classes["f0"] == ""
    assert classes["formant_dispersion"] == ""


def test_explicit_goal_profile_param_overrides_result_profile():
    """A renderer can pass an explicit profile to re-render the same
    result under a different overlay (e.g. comparison view)."""
    from vocal_analyzer.models.profiles import CUSTOM_TRACKING_ONLY

    result = _make_result(pitch_median=200.0)
    assert result.goal_profile == "feminine_reference"
    displays = build_metric_displays(result, goal_profile=CUSTOM_TRACKING_ONLY)
    classes = {d.key: d.classification for d in displays if d.key in {"f0", "formant_dispersion"}}
    assert classes["f0"] == ""
    assert classes["formant_dispersion"] == ""


# ── Coherence tile (#101) ────────────────────────────────────────────────────


def test_coherence_tile_omitted_when_result_has_no_record() -> None:
    """No coherence record on the result -> no tile in the display list."""
    result = _make_result()
    assert result.f0_tilt_coherence is None
    displays = build_metric_displays(result)
    assert not any(d.key == "f0_tilt_coherence" for d in displays)


def test_coherence_tile_renders_classification_and_score() -> None:
    from vocal_analyzer.models.results import F0TiltCoherence

    result = _make_result()
    result.f0_tilt_coherence = F0TiltCoherence(score=0.82, classification="matched")
    displays = build_metric_displays(result)
    coherence_display = next((d for d in displays if d.key == "f0_tilt_coherence"), None)
    assert coherence_display is not None
    assert coherence_display.category.value == "coherence"
    assert coherence_display.classification == "matched"
    assert coherence_display.formatted_value == "matched (0.82)"


def test_coherence_tile_extras_carry_evidence_when_degraded() -> None:
    from vocal_analyzer.models.results import F0TiltCoherence, MetricEvidence

    result = _make_result()
    result.f0_tilt_coherence = F0TiltCoherence(score=0.5, classification="neutral")
    result.metric_evidence["f0_tilt_coherence"] = MetricEvidence(
        confidence="low", reasons=["low_snr"]
    )
    displays = build_metric_displays(result)
    coherence_display = next(d for d in displays if d.key == "f0_tilt_coherence")
    assert coherence_display.extras["confidence"] == "low"
    assert coherence_display.extras["confidence_reasons"] == ["low_snr"]


def test_coherence_tile_renders_under_tracking_only_profile() -> None:
    """Coherence is descriptive percentile math — it renders for any profile."""
    from vocal_analyzer.models.profiles import CUSTOM_TRACKING_ONLY
    from vocal_analyzer.models.results import F0TiltCoherence

    result = _make_result()
    result.goal_profile = "custom_tracking_only"
    result.f0_tilt_coherence = F0TiltCoherence(score=0.8, classification="matched")
    displays = build_metric_displays(result, goal_profile=CUSTOM_TRACKING_ONLY)
    coherence_display = next((d for d in displays if d.key == "f0_tilt_coherence"), None)
    assert coherence_display is not None
    assert coherence_display.classification == "matched"


# ---------------------------------------------------------------------------
# Speaker-similarity registration
# ---------------------------------------------------------------------------


def _speaker_similarity(**overrides) -> SpeakerSimilarityResult:
    defaults = dict(
        cosine_similarity=0.842,
        reference_name="my_target",
        embedding_model_name="wespeaker_voxceleb_resnet34",
        embedding_model_version="LM",
        reference_model_name="wespeaker_voxceleb_resnet34",
        reference_model_version="LM",
    )
    defaults.update(overrides)
    return SpeakerSimilarityResult(**defaults)


def test_speaker_similarity_tile_absent_when_result_missing() -> None:
    result = _make_result()
    displays = build_metric_displays(result)

    assert not any(d.key == "speaker_similarity" for d in displays)


@pytest.mark.parametrize(
    ("reason", "shown"),
    [("model_not_installed", True), ("model_not_downloaded", False), ("no_reference", False)],
)
def test_unmeasured_speaker_similarity_row_only_for_browser_without_model(
    reason: str, shown: bool
) -> None:
    """Only the browser's missing-model reason adds a row; it carries no value or tier."""
    evidence = MetricEvidence(confidence="unavailable", reasons=(reason,))
    displays = build_metric_displays(_make_result(metric_evidence={"speaker_similarity": evidence}))
    rows = [d for d in displays if d.key == "speaker_similarity"]

    assert bool(rows) is shown
    if shown:
        (row,) = rows
        assert row.value is None
        assert row.extras["unavailable_note"] == "not part of the browser version yet"
        assert "evidence_status" not in metric_display_to_dict(row)["extras"]
        status = build_evidence_status(displays)
        assert "speaker_similarity" not in {m["key"] for m in status["metrics"]}


def test_speaker_similarity_tile_present_when_result_set() -> None:
    result = _make_result(speaker_similarity=_speaker_similarity())
    displays = build_metric_displays(result)

    tile = next(d for d in displays if d.key == "speaker_similarity")

    assert tile.category is MetricCategory.SECONDARY
    assert tile.value == pytest.approx(0.842)
    assert tile.formatted_value == "0.842"
    # No classification — descriptive cue, not a band-overlaid metric.
    assert tile.classification == ""
    assert "tracking cue" in tile.tooltip.lower()
    assert "not" in tile.tooltip.lower()


def test_speaker_similarity_extras_expose_reference_and_models() -> None:
    result = _make_result(
        speaker_similarity=_speaker_similarity(
            reference_name="alice_target",
            embedding_model_version="LM",
            reference_model_version="LM-2025-03",
        ),
    )
    tile = next(d for d in build_metric_displays(result) if d.key == "speaker_similarity")

    assert tile.extras["reference_name"] == "alice_target"
    assert tile.extras["embedding_model_name"] == ("wespeaker_voxceleb_resnet34")
    assert tile.extras["embedding_model_version"] == "LM"
    assert tile.extras["reference_model_name"] == ("wespeaker_voxceleb_resnet34")
    assert tile.extras["reference_model_version"] == "LM-2025-03"


def test_speaker_similarity_extras_flow_evidence_through() -> None:
    evidence = MetricEvidence(
        confidence="moderate",
        reasons=("descriptive_cue",),
    )
    result = _make_result(
        speaker_similarity=_speaker_similarity(),
        metric_evidence={"speaker_similarity": evidence},
    )
    tile = next(d for d in build_metric_displays(result) if d.key == "speaker_similarity")

    assert tile.extras["confidence"] == "moderate"
    assert tile.extras["confidence_reasons"] == ["descriptive_cue"]


def test_speaker_similarity_tile_round_trips_through_dict() -> None:
    result = _make_result(speaker_similarity=_speaker_similarity())
    tile = next(d for d in build_metric_displays(result) if d.key == "speaker_similarity")

    data = metric_display_to_dict(tile)

    assert data["key"] == "speaker_similarity"
    assert data["category"] == "secondary"
    assert data["extras"]["reference_name"] == "my_target"


def test_resonance_family_default_is_formant_dispersion():
    """LOCKED policy (§4): formant dispersion is resonance's canonical default."""
    assert family_default_key(MetricFamily.RESONANCE) == "formant_dispersion"
    assert is_family_default("formant_dispersion") is True
    assert metric_family("formant_dispersion") is MetricFamily.RESONANCE


def test_vtl_and_formant_medians_are_resonance_but_not_default():
    """VTL (cm) and F1/F2/F3 share the resonance family but never lead it."""
    for key in ("vtl_cm", "f1_median", "f2_median", "f3_median"):
        assert metric_family(key) is MetricFamily.RESONANCE
        assert is_family_default(key) is False


def test_each_family_has_exactly_one_default_metric():
    """Every non-OTHER family declares exactly one canonical default."""
    for family in (
        MetricFamily.PITCH,
        MetricFamily.RESONANCE,
        MetricFamily.WEIGHT_QUALITY,
        MetricFamily.SPECTRAL,
    ):
        default = family_default_key(family)
        assert default is not None
        assert metric_family(default) is family
        assert is_family_default(default) is True


def test_untagged_keys_resolve_to_other_family():
    assert metric_family("duration_seconds") is MetricFamily.OTHER
    assert metric_family("warning_0") is MetricFamily.OTHER
    assert is_family_default("duration_seconds") is False


def test_metric_display_derives_family_from_key():
    """family / is_family_default are derived, not caller-supplied."""
    display = MetricDisplay(
        key="formant_dispersion",
        label="Resonance",
        category=MetricCategory.PRIMARY,
    )
    assert display.family is MetricFamily.RESONANCE
    assert display.is_family_default is True

    other = MetricDisplay(key="vtl_cm", label="VTL", category=MetricCategory.SECONDARY)
    assert other.family is MetricFamily.RESONANCE
    assert other.is_family_default is False


def test_metric_display_to_dict_carries_family_fields():
    result = _make_result()
    dispersion = next(m for m in build_metric_displays(result) if m.key == "formant_dispersion")
    payload = metric_display_to_dict(dispersion)
    assert payload["family"] == "Resonance"
    assert payload["is_family_default"] is True


def test_residual_h1_is_experimental_detail_only():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
            residual_h1_db=1.3,
            preferred_metric="residual_h1",
        )
    )
    metrics = {m.key: m for m in build_metric_displays(result)}
    assert metrics["voice_quality"].value == 2.7
    assert metrics["residual_h1_db"].value == 1.3
    assert (
        metric_display_to_dict(metrics["residual_h1_db"])["extras"]["evidence_status"]["tier"]
        == "experimental"
    )
