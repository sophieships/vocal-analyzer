"""Tests for the per-metric confidence levels and reason codes."""

from vocal_analyzer.engine.metric_evidence import build_metric_evidence
from vocal_analyzer.engine.quality import CLIPPING_WARNING_FRACTION


def _evidence(
    *,
    pitch_median_hz: float = 150.0,
    f1_median_hz: float | None = 500.0,
    sample_rate_hz: int = 44_100,
    estimated_snr_db: float | None = 40.0,
    has_voice_quality: bool = True,
    has_formant_dispersion: bool = True,
    voice_quality_correction_failed: bool = False,
    voice_quality_ltas_unavailable: bool = False,
    voice_quality_perturbation_unavailable: bool = False,
    clipping_fraction: float = 0.0,
    sibilant_method: str = "energy",
    has_sibilants: bool = False,
    sibilant_segment_count: int | None = None,
    sibilant_result_method: str | None = None,
    sibilant_word_gated_reason: str | None = None,
    coherence: object | None = None,
    has_speaker_similarity: bool = False,
    speaker_similarity_reason: str | None = None,
):
    from vocal_analyzer.models.results import F0TiltCoherence

    if coherence is None:
        coherence = F0TiltCoherence(score=0.8, classification="matched")
    return build_metric_evidence(
        pitch_median_hz=pitch_median_hz,
        f1_median_hz=f1_median_hz,
        sample_rate_hz=sample_rate_hz,
        estimated_snr_db=estimated_snr_db,
        clipping_fraction=clipping_fraction,
        has_voice_quality=has_voice_quality,
        has_formant_dispersion=has_formant_dispersion,
        voice_quality_correction_failed=voice_quality_correction_failed,
        voice_quality_ltas_unavailable=voice_quality_ltas_unavailable,
        voice_quality_perturbation_unavailable=voice_quality_perturbation_unavailable,
        sibilant_method=sibilant_method,
        has_sibilants=has_sibilants,
        sibilant_segment_count=sibilant_segment_count,
        sibilant_result_method=sibilant_result_method,
        sibilant_word_gated_reason=sibilant_word_gated_reason,
        coherence=coherence,
        has_speaker_similarity=has_speaker_similarity,
        speaker_similarity_reason=speaker_similarity_reason,
    )


def test_build_metric_evidence_clean_recording_is_high_confidence() -> None:
    evidence = _evidence()
    assert evidence["pitch"].confidence == "high"
    assert evidence["resonance"].confidence == "high"
    assert evidence["resonance"].reasons == ()
    assert evidence["voice_quality"].confidence == "high"
    assert evidence["voice_quality"].reasons == ()


def test_build_metric_evidence_clipping_downgrades_affected_metrics() -> None:
    evidence = _evidence(
        clipping_fraction=CLIPPING_WARNING_FRACTION,
        has_sibilants=True,
        sibilant_segment_count=4,
    )

    assert evidence["pitch"].confidence == "moderate"
    assert evidence["pitch"].reasons == ("clipping_detected",)
    assert evidence["resonance"].confidence == "moderate"
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["sibilants"].confidence == "low"
    assert evidence["resonance"].reasons == ("clipping_detected",)
    assert evidence["voice_quality"].reasons == ("clipping_detected",)
    assert "clipping_detected" in evidence["sibilants"].reasons


def test_build_metric_evidence_low_sample_rate_marks_resonance_unavailable() -> None:
    evidence = _evidence(
        sample_rate_hz=12_000,
        has_voice_quality=False,
        has_formant_dispersion=False,
    )
    assert evidence["resonance"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in evidence["resonance"].reasons
    assert evidence["voice_quality"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in evidence["voice_quality"].reasons


def test_build_metric_evidence_missing_formant_dispersion_is_unavailable() -> None:
    evidence = _evidence(has_formant_dispersion=False)
    assert evidence["resonance"].confidence == "unavailable"
    assert evidence["resonance"].reasons == ("insufficient_usable_formants",)


def test_noisy_clipped_pitch_stays_available_with_both_warnings() -> None:
    evidence = _evidence(estimated_snr_db=20.0, clipping_fraction=0.01, pitch_median_hz=250.0)
    assert evidence["pitch"].confidence == "low"
    assert evidence["pitch"].reasons == ("low_snr", "clipping_detected")
    assert evidence["resonance"].confidence == "unavailable"


def test_unknown_snr_and_subthreshold_clipping_do_not_flag_pitch() -> None:
    evidence = _evidence(estimated_snr_db=None, clipping_fraction=0.00099)
    assert evidence["pitch"].confidence == "high"
    assert evidence["pitch"].reasons == ()


def test_build_metric_evidence_all_caveats_push_resonance_to_unavailable() -> None:
    evidence = _evidence(
        pitch_median_hz=220.0,
        f1_median_hz=260.0,
        estimated_snr_db=20.0,
    )
    assert evidence["resonance"].confidence == "unavailable"
    assert set(evidence["resonance"].reasons) == {
        "high_f0_burg_instability",
        "source_filter_coupling",
        "low_snr",
    }


def test_build_metric_evidence_missing_voice_quality_is_unavailable() -> None:
    evidence = _evidence(has_voice_quality=False)
    assert evidence["voice_quality"].confidence == "unavailable"
    assert evidence["voice_quality"].reasons == ("voice_quality_extraction_failed",)


def test_build_metric_evidence_sibilants_unavailable_below_sample_rate() -> None:
    evidence = _evidence(sample_rate_hz=12_000, has_sibilants=False)

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("sample_rate_below_16khz",)


def test_build_metric_evidence_sibilants_unavailable_when_not_detected() -> None:
    evidence = _evidence(has_sibilants=False)

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_detected",)


def test_build_metric_evidence_sibilants_low_confidence_when_low_snr() -> None:
    evidence = _evidence(
        estimated_snr_db=20.0,
        has_sibilants=True,
        sibilant_segment_count=4,
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("heuristic_detector", "low_snr")


def test_build_metric_evidence_sibilants_low_confidence_when_low_coverage() -> None:
    evidence = _evidence(has_sibilants=True, sibilant_segment_count=2)

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == (
        "heuristic_detector",
        "sibilant_low_coverage",
    )


def test_build_metric_evidence_sibilants_moderate_for_normal_heuristic() -> None:
    evidence = _evidence(has_sibilants=True, sibilant_segment_count=3)

    assert evidence["sibilants"].confidence == "moderate"
    assert evidence["sibilants"].reasons == ("heuristic_detector",)


def test_build_metric_evidence_sibilants_high_for_word_gated_agreement() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=True,
        sibilant_segment_count=4,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "high"
    assert evidence["sibilants"].reasons == ("word_gated",)


def test_build_metric_evidence_word_gated_low_when_low_snr() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        estimated_snr_db=20.0,
        has_sibilants=True,
        sibilant_segment_count=4,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("word_gated", "low_snr")


def test_build_metric_evidence_word_gated_low_when_low_coverage() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=True,
        sibilant_segment_count=2,
        sibilant_word_gated_reason="ok",
    )

    assert evidence["sibilants"].confidence == "low"
    assert evidence["sibilants"].reasons == ("word_gated", "sibilant_low_coverage")


def test_build_metric_evidence_word_gated_flags_no_frames_in_words() -> None:
    """Qualifying words matched, but every frame inside them was rejected.

    Distinct from the energy path's generic ``no_sibilant_detected`` so
    the UI can tell a user that the gate *did* find s/z words — the
    spectral detector just rejected every frame inside them.
    """
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_frames_detected",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_frames_in_words",)


def test_build_metric_evidence_phone_gated_flags_no_frames_in_phones() -> None:
    evidence = _evidence(
        sibilant_method="word_gated",
        has_sibilants=False,
        sibilant_word_gated_reason="no_sibilant_frames_in_phones",
    )

    assert evidence["sibilants"].confidence == "unavailable"
    assert evidence["sibilants"].reasons == ("no_sibilant_frames_in_phones",)


def test_build_metric_evidence_voice_quality_flags_high_f0_and_low_snr() -> None:
    evidence = _evidence(pitch_median_hz=360.0, estimated_snr_db=20.0)
    assert evidence["voice_quality"].confidence == "low"
    assert "high_f0_suppression" in evidence["voice_quality"].reasons
    assert "low_snr" in evidence["voice_quality"].reasons


def test_build_metric_evidence_voice_quality_flags_correction_failed() -> None:
    evidence = _evidence(voice_quality_correction_failed=True)
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["voice_quality"].reasons == ("correction_failed",)


# ── Threshold-boundary pins ────────────────────────────────────────────
#
# The policy in ``build_metric_evidence`` uses strict ``>`` comparators
# at several thresholds. A future refactor that flips them to ``>=``
# would silently shift the confidence string for every recording that
# happens to land exactly on the boundary. The tests below pin the
# at-vs-just-above behavior for each threshold so that class of
# regression fails in pytest rather than only in a baseline re-bless.


def test_build_metric_evidence_pitch_200_boundary_is_high() -> None:
    at_boundary = _evidence(pitch_median_hz=200.0)
    just_above = _evidence(pitch_median_hz=200.1)
    assert at_boundary["resonance"].confidence == "high"
    assert just_above["resonance"].confidence == "moderate"
    assert "high_f0_burg_instability" in just_above["resonance"].reasons


def test_build_metric_evidence_snr_30_boundary_is_high() -> None:
    at_boundary = _evidence(estimated_snr_db=30.0)
    just_below = _evidence(estimated_snr_db=29.9)
    for metric in ("pitch", "resonance"):
        assert at_boundary[metric].confidence == "high"
        assert at_boundary[metric].reasons == ()
        assert just_below[metric].confidence == "moderate"
        assert just_below[metric].reasons == ("low_snr",)


def test_build_metric_evidence_voice_quality_f0_175_boundary_is_high() -> None:
    at_boundary = _evidence(pitch_median_hz=175.0)
    just_above = _evidence(pitch_median_hz=175.1)
    assert at_boundary["voice_quality"].confidence == "high"
    assert "high_f0_suppression" not in at_boundary["voice_quality"].reasons
    assert just_above["voice_quality"].confidence == "low"
    assert "high_f0_suppression" in just_above["voice_quality"].reasons


def test_build_metric_evidence_sample_rate_16khz_boundary() -> None:
    at_boundary = _evidence(sample_rate_hz=16_000)
    below_boundary = _evidence(
        sample_rate_hz=15_999,
        has_voice_quality=False,
        has_formant_dispersion=False,
    )
    assert at_boundary["resonance"].confidence == "high"
    assert below_boundary["resonance"].confidence == "unavailable"
    assert "sample_rate_below_16khz" in below_boundary["resonance"].reasons


def test_metric_evidence_includes_f0_tilt_coherence_high_when_inputs_clean() -> None:
    evidence = _evidence()
    assert "f0_tilt_coherence" in evidence
    assert evidence["f0_tilt_coherence"].confidence == "high"
    assert evidence["f0_tilt_coherence"].reasons == ()


def test_metric_evidence_f0_tilt_coherence_inherits_worse_pitch_or_voice_quality() -> None:
    """Confidence should track the lower of pitch / voice_quality."""
    evidence = _evidence(estimated_snr_db=10.0)  # low_snr drops voice_quality + resonance
    assert evidence["voice_quality"].confidence == "low"
    assert evidence["f0_tilt_coherence"].confidence == "low"
    assert "low_snr" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_f0_tilt_coherence_unavailable_when_input_missing() -> None:
    """When the coherence helper returned None, evidence reports
    unavailable / insufficient_data."""
    evidence = build_metric_evidence(
        pitch_median_hz=150.0,
        f1_median_hz=500.0,
        sample_rate_hz=44_100,
        estimated_snr_db=40.0,
        has_voice_quality=True,
        has_formant_dispersion=True,
        voice_quality_correction_failed=False,
        coherence=None,
    )
    assert evidence["f0_tilt_coherence"].confidence == "unavailable"
    assert evidence["f0_tilt_coherence"].reasons == ("insufficient_data",)


def test_metric_evidence_f0_tilt_coherence_merges_upstream_reasons_when_unavailable() -> None:
    """When coherence is None but voice_quality already flagged caveats,
    the coherence record should cite them so the UI can show a real
    cause instead of a bare 'insufficient_data'."""
    evidence = build_metric_evidence(
        pitch_median_hz=180.0,  # high_f0_suppression
        f1_median_hz=500.0,
        sample_rate_hz=44_100,
        estimated_snr_db=10.0,  # low_snr
        has_voice_quality=True,
        has_formant_dispersion=True,
        voice_quality_correction_failed=False,
        coherence=None,
    )
    reasons = evidence["f0_tilt_coherence"].reasons
    assert reasons[0] == "insufficient_data"
    assert "high_f0_suppression" in reasons
    assert "low_snr" in reasons


def test_metric_evidence_f0_tilt_coherence_unions_pitch_and_voice_quality_reasons() -> None:
    """When both metric inputs flag distinct caveats, coherence carries both."""
    evidence = _evidence(
        pitch_median_hz=180.0,  # > HIGH_F0_SUPPRESSION_HZ (175)
        estimated_snr_db=10.0,  # low_snr triggers
    )
    assert evidence["f0_tilt_coherence"].reasons == ("high_f0_suppression", "low_snr")


def test_missing_voice_quality_preserves_pitch_warning_in_coherence() -> None:
    evidence = build_metric_evidence(
        pitch_median_hz=150.0,
        f1_median_hz=None,
        sample_rate_hz=8_000,
        estimated_snr_db=None,
        clipping_fraction=0.01,
        has_voice_quality=False,
        has_formant_dispersion=False,
        voice_quality_correction_failed=False,
    )
    assert evidence["f0_tilt_coherence"].reasons == (
        "insufficient_data",
        "sample_rate_below_16khz",
        "clipping_detected",
    )


def test_metric_evidence_voice_quality_carries_ltas_unavailable_without_degrading() -> None:
    """LTAS missing while H1-H2 / CPPS healthy → reason is recorded but
    confidence ladder is unchanged. LTAS is a complement, not a gate."""
    evidence = _evidence(voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" in evidence["voice_quality"].reasons
    assert evidence["voice_quality"].confidence == "high"


def test_metric_evidence_coherence_inherits_ltas_unavailable() -> None:
    """When coherence is computed, its reason union picks up the new token."""
    evidence = _evidence(voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_voice_quality_carries_perturbation_unavailable_without_degrading() -> None:
    """Missing jitter/shimmer records a reason while keeping confidence high."""
    evidence = _evidence(voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" in evidence["voice_quality"].reasons
    assert evidence["voice_quality"].confidence == "high"


def test_metric_evidence_coherence_inherits_perturbation_unavailable() -> None:
    evidence = _evidence(voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" in evidence["f0_tilt_coherence"].reasons


def test_metric_evidence_does_not_emit_ltas_unavailable_when_voice_quality_missing() -> None:
    """The ltas_unavailable reason only fires inside the voice_quality
    populated branch — when voice_quality is None, the reason must not
    appear (the structural guard at the call site enforces this; lock
    the contract here so a refactor can't move the append outside)."""
    evidence = _evidence(has_voice_quality=False, voice_quality_ltas_unavailable=True)
    assert "ltas_unavailable" not in evidence["voice_quality"].reasons


def test_metric_evidence_skips_perturbation_reason_when_vq_missing() -> None:
    evidence = _evidence(has_voice_quality=False, voice_quality_perturbation_unavailable=True)
    assert "perturbation_unavailable" not in evidence["voice_quality"].reasons
