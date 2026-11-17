"""Tests for the data-only summary generator.

See the metric registry tests (``test_metric_registry.py``) for
value-extraction coverage. The behavior covered here is the prose summary
paragraph that :func:`generate_summary` builds from an
:class:`AnalysisResult`.
"""

from __future__ import annotations

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    MetricEvidence,
    PerVowelFormantAnalysis,
    PitchResult,
    VoiceQualityResult,
    VowelClassSummary,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.interpreter import generate_summary


def _make_result(
    pitch_median: float = 170.0,
    f2_median: float = 1600.0,
    per_vowel_f3: float | None = 2825.0,
    hnr: float = 22.0,
    spectral_tilt: float | None = 4.8,
    voice_quality: VoiceQualityResult | None = None,
    std_dev: float = 30.0,
    std_dev_semitones: float | None = 3.2,
    include_whole: bool = True,
    include_per_vowel: bool = True,
    include_vowel_summary: bool = False,
    vowel_summary_count: int | None = None,
    duration_seconds: float = 5.0,
) -> AnalysisResult:
    vowel_summary_count = (
        1 if include_vowel_summary and vowel_summary_count is None else vowel_summary_count or 0
    )
    vowel_summary_templates = [
        ("open", 520.0, f2_median + 50.0, per_vowel_f3),
        ("close-front", 330.0, f2_median + 420.0, 2800.0),
        ("close-back", 360.0, f2_median - 250.0, 2750.0),
    ]
    whole_recording = None
    if include_whole:
        whole_recording = WholeRecordingFormantAnalysis(
            f1_median=500.0,
            f2_median=f2_median,
            f3_median=2800.0,
            num_voiced_frames=100,
            f4_median=3900.0,
            formant_dispersion_hz=1133.3,
            vtl_cm=15.44,
        )

    per_vowel = None
    if include_per_vowel:
        per_vowel = PerVowelFormantAnalysis(
            aggregate=FormantAggregate(
                f1_median=520.0,
                f2_median=f2_median + 50.0,
                f3_median=per_vowel_f3,
            ),
            vowel_summaries=[
                VowelClassSummary(
                    vowel_class=vowel_class,
                    count=1,
                    f1_median=f1_value,
                    f2_median=f2_value,
                    f3_median=f3_value,
                    f1_std=0.0,
                    f2_std=0.0,
                )
                for vowel_class, f1_value, f2_value, f3_value in vowel_summary_templates[
                    :vowel_summary_count
                ]
            ],
        )

    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=duration_seconds,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=pitch_median,
            median=pitch_median,
            min=pitch_median - 30,
            max=pitch_median + 30,
            std_dev=std_dev,
            range=60.0,
            percentage_voiced=0.85,
            std_dev_semitones=std_dev_semitones,
        ),
        formants=FormantResult(
            whole_recording=whole_recording,
            per_vowel=per_vowel,
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=hnr),
        voice_quality=voice_quality
        if voice_quality is not None
        else (
            VoiceQualityResult(
                raw_h1_h2_db=spectral_tilt,
                corrected_h1_h2_db=3.9 if spectral_tilt is not None else None,
                h1_a3_db=2.7 if spectral_tilt is not None else None,
                preferred_metric="h1_a3" if spectral_tilt is not None else None,
            )
            if spectral_tilt is not None
            else None
        ),
        measurement_warnings=[],
        spectral_tilt=spectral_tilt,
    )


# ── Pitch / dispersion narrative branches ──────────────────────────────────


def test_summary_mentions_dual_mode_when_per_vowel_available():
    result = _make_result(include_vowel_summary=True, vowel_summary_count=3)
    summary = generate_summary(result)
    assert "Per-vowel analysis found" in summary
    assert "F1, F2 and F3 depend on which vowels were spoken." in summary


def test_summary_low_voicing_warning():
    result = _make_result()
    result.pitch = PitchResult(
        mean=170.0,
        median=170.0,
        min=140.0,
        max=200.0,
        std_dev=30.0,
        range=60.0,
        percentage_voiced=0.3,
        std_dev_semitones=3.2,
    )
    summary = generate_summary(result)
    assert "30%" in summary


def test_summary_mentions_voice_quality_when_available():
    result = _make_result()
    summary = generate_summary(result)
    assert "voice quality is described with h1*-a3* at 2.7 db" in summary.lower()


def test_summary_omits_confidence_note_when_all_metrics_are_high() -> None:
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(confidence="high"),
        "voice_quality": MetricEvidence(confidence="high"),
    }
    summary = generate_summary(result)
    assert "measurement confidence" not in summary.lower()


def test_summary_reports_degraded_resonance_and_voice_quality() -> None:
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(
            confidence="low",
            reasons=["high_f0_burg_instability", "low_snr"],
        ),
        "voice_quality": MetricEvidence(confidence="low", reasons=["low_snr"]),
    }
    summary = generate_summary(result)
    assert "measurement confidence" in summary.lower()
    assert "resonance (low confidence: high f0 above 200 hz, low snr)" in summary.lower()
    assert "voice quality (low confidence: low snr)" in summary.lower()
    assert "pitch" not in summary.lower().split("measurement confidence:")[-1]


_MULTI_VOWEL_HINT_MARKER = "multi-vowel speech samples typically give"


def test_summary_multi_vowel_hint_triggers_at_exactly_three_seconds() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=2, duration_seconds=3.0)
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


def test_summary_multi_vowel_hint_suppressed_just_below_three_seconds() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=2, duration_seconds=2.999)
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


def test_summary_multi_vowel_hint_suppressed_when_three_vowel_classes() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=3, duration_seconds=5.0)
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


def test_summary_uses_per_vowel_evidence_counts_when_available() -> None:
    from vocal_analyzer.models.results import PerVowelEvidence

    result = _make_result(include_vowel_summary=True, vowel_summary_count=1, duration_seconds=5.0)
    result.formants.per_vowel.evidence = PerVowelEvidence(
        segment_count=18,
        vowel_class_count=4,
        mean_stability=0.85,
    )
    summary = generate_summary(result)
    # Narrow-coverage flag must be suppressed because evidence reports
    # 4 vowel classes even though the raw summary list has only 1.
    assert "narrow coverage" not in summary.lower()
    assert "18 vowel segment" in summary.lower()
    assert "4 vowel class" in summary.lower()


def test_summary_flags_narrow_coverage_using_evidence_counts() -> None:
    from vocal_analyzer.models.results import PerVowelEvidence

    result = _make_result(include_vowel_summary=True, vowel_summary_count=3, duration_seconds=5.0)
    result.formants.per_vowel.evidence = PerVowelEvidence(
        segment_count=4,
        vowel_class_count=2,
    )
    summary = generate_summary(result)
    assert "narrow coverage" in summary.lower()


# ── Goal-profile lead paragraph ──────────────────────────────────────────────


def test_summary_tracking_only_profile_emits_value_only_lead() -> None:
    """tracking-only must not format `None` into the reference-band sentence."""
    result = _make_result(pitch_median=180.0)
    result.goal_profile = "custom_tracking_only"
    summary = generate_summary(result)
    assert "None-labeled" not in summary
    assert summary.startswith(
        "Your median pitch is 180 Hz. Your resonance (formant dispersion) is 1133 Hz.\n\n"
    )
    # Classification phrasing must be absent from the lead paragraph.
    assert "reference range" not in summary


def test_summary_tracking_only_profile_includes_dispersion_value_when_present() -> None:
    result = _make_result(pitch_median=180.0)
    result.goal_profile = "custom_tracking_only"
    summary = generate_summary(result)
    assert "formant dispersion" in summary.lower()
    assert "1133 Hz" in summary


def test_summary_tracking_only_profile_omits_dispersion_when_absent() -> None:
    result = _make_result(pitch_median=180.0, include_whole=False, include_per_vowel=False)
    result.goal_profile = "custom_tracking_only"
    summary = generate_summary(result)
    assert summary.startswith("Your median pitch is 180 Hz.\n\n")
    assert "formant dispersion" not in summary.lower()


def test_summary_masculine_reference_uses_classification_lead() -> None:
    """Reference profiles still emit reference-band classification language."""
    result = _make_result(pitch_median=120.0)
    result.goal_profile = "masculine_reference"
    summary = generate_summary(result)
    assert "Your median pitch (120 Hz) falls within the masculine reference range." in summary


def test_summary_profile_override_drives_classification_language() -> None:
    """generate_summary's optional ``profile`` overrides the classification the
    prose is built from (the web read path passes the live resolved profile so
    a saved session's summary reflects the same bands its metrics were rebuilt
    through — #346). The stored goal_profile is ignored when a profile is
    passed."""
    from vocal_analyzer.models.profiles import get_profile

    # A feminine-profile result summarized through the feminine profile names a
    # reference band; through the tracking-only profile it goes value-only.
    result = _make_result(pitch_median=210.0)
    result.goal_profile = "feminine_reference"

    feminine = generate_summary(result, profile=get_profile("feminine_reference"))
    assert "reference range" in feminine

    tracking = generate_summary(result, profile=get_profile("custom_tracking_only"))
    assert "reference range" not in tracking
    assert tracking.startswith("Your median pitch is 210 Hz.")

    # Omitting profile falls back to the stored goal_profile (behavior-preserving).
    assert generate_summary(result) == feminine


def test_summary_multi_vowel_hint_in_per_vowel_only_branch() -> None:
    result = _make_result(
        include_whole=False,
        include_per_vowel=True,
        include_vowel_summary=True,
        vowel_summary_count=1,
        duration_seconds=5.0,
    )
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


# ── Voice-quality narrative branches ───────────────────────────────────────


def test_summary_mentions_suppressed_high_f0_raw_voice_quality() -> None:
    result = _make_result(
        pitch_median=190.0,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )
    summary = generate_summary(result)
    assert "median pitch is above 175 hz" in summary.lower()
    assert "retained for compatibility" in summary.lower()


def test_summary_notes_correction_failed_voice_quality() -> None:
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            correction_failed=True,
        ),
    )
    summary = generate_summary(result)
    assert "corrected h1-h2" in summary.lower()
    assert "best-effort raw fallback" in summary.lower()


def test_summary_correction_failed_under_suppression_uses_also_failed_phrasing() -> None:
    result = _make_result(
        pitch_median=190.0,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=True,
        ),
    )
    summary = generate_summary(result)
    assert "median pitch is above 175 hz" in summary.lower()
    assert "retained for compatibility" in summary.lower()
    assert "corrected h1-h2 / h1-a3 pipeline also failed" in summary.lower()
    assert "best-effort raw fallback" not in summary.lower()


def test_summary_reports_unavailable_voice_quality_even_with_spectral_tilt():
    result = AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=170.0,
            median=170.0,
            min=140.0,
            max=200.0,
            std_dev=30.0,
            range=60.0,
            percentage_voiced=0.85,
            std_dev_semitones=3.2,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0,
                f2_median=1600.0,
                f3_median=2800.0,
                num_voiced_frames=100,
                f4_median=3900.0,
                formant_dispersion_hz=1133.3,
                vtl_cm=15.44,
            ),
            per_vowel=None,
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
        voice_quality=None,
        spectral_tilt=4.8,
        measurement_warnings=[],
    )
    summary = generate_summary(result)
    assert "voice-quality detail is unavailable" in summary.lower()


def test_summary_label_matches_fallback_value_when_preferred_metric_unset():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
        ),
    )
    summary = generate_summary(result)
    assert "h1*-a3* at 2.7 db" in summary.lower()


# ── Measurement warnings + dispersion fallbacks ────────────────────────────


def test_summary_includes_measurement_warning_text() -> None:
    result = _make_result()
    result.measurement_warnings = [
        "F0 is close to F1, which increases source-filter coupling and can bias measurements.",
    ]
    summary = generate_summary(result)
    assert "measurement cautions" in summary.lower()
    assert "source-filter coupling" in summary.lower()


def test_summary_reports_when_formants_are_unavailable():
    result = _make_result(include_whole=False, include_per_vowel=False)
    summary = generate_summary(result)
    message = "This recording gave no usable formants, so resonance is not measured."
    assert summary.count(message) == 1
    assert "Try a longer recording." in summary
    assert "did not give a reliable resonance value" not in summary
    assert "saved before whole-recording resonance was measured" not in summary


def test_summary_explains_when_whole_recording_lacks_usable_dispersion():
    result = _make_result(include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = None
    result.formants.whole_recording.vtl_cm = None
    summary = generate_summary(result)
    explanation = (
        "The formants found did not give a reliable resonance value, so resonance is not measured."
    )
    assert summary.count(explanation) == 1
    assert "reference range" in summary.split("\n\n")[0]


def test_summary_per_vowel_only_mixed_classes_uses_readable_labels():
    result = _make_result(include_whole=False, include_per_vowel=True)
    assert result.formants.per_vowel is not None
    result.formants.per_vowel.vowel_summaries = [
        VowelClassSummary(
            vowel_class="close-front",
            count=1,
            f1_median=350.0,
            f2_median=1750.0,
            f3_median=2900.0,
            f1_std=0.0,
            f2_std=0.0,
        ),
        VowelClassSummary(
            vowel_class="open",
            count=1,
            f1_median=700.0,
            f2_median=1300.0,
            f3_median=2700.0,
            f1_std=0.0,
            f2_std=0.0,
        ),
    ]
    summary = generate_summary(result)
    assert "saved before whole-recording resonance was measured" in summary
    assert "per-vowel formants only" in summary
    assert "gave no usable formants" not in summary
    assert "weighted by stability and duration" in summary


def test_summary_reports_both_feminine_pitch_and_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1200.0
    result.formants.whole_recording.vtl_cm = 14.58
    summary = generate_summary(result)
    lowered = summary.lower()
    assert "median pitch (210 hz) and resonance both fall within" in lowered
    assert "feminine reference range" in lowered


def test_summary_calls_out_when_pitch_is_ahead_of_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1000.0
    result.formants.whole_recording.vtl_cm = 17.5
    summary = generate_summary(result)
    assert summary.startswith(
        "Your median pitch (210 Hz) falls within the feminine reference range. "
        "Your resonance falls within the masculine reference range. "
        "Pitch and resonance can change separately.\n\n"
    )


def test_summary_androgynous_pitch_names_each_range_once():
    result = _make_result(pitch_median=160.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1000.0
    summary = generate_summary(result)
    assert summary.startswith(
        "Your median pitch (160 Hz) falls within the androgynous reference range. "
        "Your resonance falls within the masculine reference range. "
        "Pitch and resonance can change separately.\n\n"
    )
