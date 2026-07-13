"""Tests for the data-only summary generator.

The legacy ``interpret_result`` / ``Insight`` API was removed in the
dashboard redesign — see the metric registry tests
(``test_metric_registry.py``) for value-extraction coverage. The remaining
behaviour worth covering here is the prose summary paragraph that
:func:`generate_summary` builds from an :class:`AnalysisResult`.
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


def test_summary_includes_formant_caveat():
    result = _make_result()
    summary = generate_summary(result)
    assert "formant" in summary.lower() or "resonance" in summary.lower()


def test_summary_mentions_dual_mode_when_per_vowel_available():
    result = _make_result(include_vowel_summary=True, vowel_summary_count=3)
    summary = generate_summary(result)
    assert "whole-recording" in summary.lower()
    assert "per-vowel" in summary.lower()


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


def test_summary_avoids_old_progress_language() -> None:
    result = _make_result(pitch_median=210.0)
    summary = generate_summary(result)
    assert "great progress" not in summary.lower()
    assert "next focus area" not in summary.lower()


_MULTI_VOWEL_HINT_MARKER = "multi-vowel speech samples typically give"


def test_summary_adds_multi_vowel_hint_for_speech_like_recordings() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=2, duration_seconds=5.0)
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


def test_summary_suppresses_multi_vowel_hint_for_short_recordings() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=1, duration_seconds=2.5)
    summary = generate_summary(result)
    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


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
    assert "Your median F0 is 180 Hz." in summary
    assert "tracking-only profile is active" in summary.lower()
    assert "without a reference-band overlay" in summary
    # Classification phrasing must be absent from the lead paragraph.
    assert "falls within the current" not in summary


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
    assert "Your median F0 is 180 Hz." in summary
    assert "formant dispersion" not in summary.lower()
    assert "tracking-only profile is active" in summary.lower()


def test_summary_masculine_reference_uses_classification_lead() -> None:
    """Reference profiles still emit reference-band classification language."""
    result = _make_result(pitch_median=120.0)
    result.goal_profile = "masculine_reference"
    summary = generate_summary(result)
    assert "falls within the current" in summary
    assert "tracking-only profile is active" not in summary.lower()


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
    assert "falls within the current" in feminine

    tracking = generate_summary(result, profile=get_profile("custom_tracking_only"))
    assert "falls within the current" not in tracking
    assert "without a reference-band overlay" in tracking

    # Omitting profile falls back to the stored goal_profile (behavior-preserving).
    assert generate_summary(result) == feminine


def test_summary_default_profile_matches_explicit_feminine_reference() -> None:
    """Default goal_profile and explicit feminine_reference must produce identical leads."""
    default_result = _make_result(pitch_median=210.0)
    explicit_result = _make_result(pitch_median=210.0)
    explicit_result.goal_profile = "feminine_reference"
    assert generate_summary(default_result) == generate_summary(explicit_result)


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


def test_summary_multi_vowel_hint_neutral_for_sustained_vowels() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=1, duration_seconds=5.0)
    summary = generate_summary(result)
    assert "deliberate sustained vowel" in summary.lower()
    assert "still reflect what was spoken" in summary.lower()


# ── Voice-quality narrative branches ───────────────────────────────────────


def test_summary_mentions_unavailable_voice_quality_for_legacy_results():
    result = _make_result(spectral_tilt=None, voice_quality=None)
    summary = generate_summary(result)
    assert "voice-quality detail is unavailable" in summary.lower()


def test_summary_mentions_suppressed_high_f0_raw_voice_quality() -> None:
    result = _make_result(
        pitch_median=190.0,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )
    summary = generate_summary(result)
    assert "median f0 is above 175 hz" in summary.lower()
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
    assert "median f0 is above 175 hz" in summary.lower()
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
    assert "couldn't extract usable formant data" in summary.lower()
    assert "whole-recording formants are present" not in summary.lower()
    assert "predates whole-recording dispersion/vtl" not in summary.lower()


def test_summary_explains_when_whole_recording_lacks_usable_dispersion():
    result = _make_result(include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = None
    result.formants.whole_recording.vtl_cm = None
    summary = generate_summary(result)
    assert "not enough usable formants" in summary.lower()
    assert "descriptively" in summary.lower()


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
    assert "predates whole-recording dispersion/vtl" in summary.lower()
    assert "descriptive only" in summary
    assert "couldn't extract usable formant data" not in summary.lower()
    assert "weighted by stability and duration" in summary


def test_summary_reports_both_feminine_pitch_and_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1200.0
    result.formants.whole_recording.vtl_cm = 14.58
    summary = generate_summary(result)
    lowered = summary.lower()
    assert "median f0 (210 hz)" in lowered
    assert "resonance proxy" in lowered
    assert "feminine-labeled reference band" in lowered


def test_summary_calls_out_when_pitch_is_ahead_of_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1000.0
    result.formants.whole_recording.vtl_cm = 17.5
    summary = generate_summary(result)
    lowered = summary.lower()
    assert "median f0 (210 hz)" in lowered
    assert "feminine-labeled reference band" in lowered
    assert "resonance proxy" in lowered
    assert "masculine-labeled reference band" in lowered


# ── Regression: old overclaiming language must not return ──────────────────


_FORBIDDEN_OVERCLAIMING_PHRASES = (
    "is in the feminine range",
    "is in the masculine range",
    "is in the androgynous range",
    "is currently in the masculine range",
    "is currently in the feminine range",
    "is currently in the androgynous range",
    "reading in the feminine range",
    "reading in the masculine range",
    "reading in the androgynous range",
    "resonance spacing is still reading",
)


def _assert_no_overclaiming_language(summary: str) -> None:
    lowered = summary.lower()
    for phrase in _FORBIDDEN_OVERCLAIMING_PHRASES:
        assert phrase not in lowered, (
            f"Summary contains disallowed classification phrasing: {phrase!r}"
        )
    assert "reference band" in lowered


def test_summary_uses_reference_band_language_for_feminine_pitch():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1200.0
    result.formants.whole_recording.vtl_cm = 14.58
    summary = generate_summary(result)
    _assert_no_overclaiming_language(summary)


def test_summary_uses_reference_band_language_for_masculine_pitch():
    result = _make_result(pitch_median=130.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1050.0
    result.formants.whole_recording.vtl_cm = 17.0
    summary = generate_summary(result)
    _assert_no_overclaiming_language(summary)


def test_summary_uses_reference_band_language_for_androgynous_pitch():
    result = _make_result(pitch_median=160.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1140.0
    result.formants.whole_recording.vtl_cm = 15.7
    summary = generate_summary(result)
    _assert_no_overclaiming_language(summary)


def test_summary_uses_reference_band_language_without_whole_recording():
    result = _make_result(pitch_median=210.0, include_whole=False, include_per_vowel=False)
    summary = generate_summary(result)
    lowered = summary.lower()
    for phrase in _FORBIDDEN_OVERCLAIMING_PHRASES:
        assert phrase not in lowered
    assert "reference band" in lowered


def test_summary_dual_mode_mixed_classes_compare_against_per_vowel_aggregate():
    result = _make_result(include_whole=True, include_per_vowel=True)
    assert result.formants.whole_recording is not None
    assert result.formants.per_vowel is not None

    result.formants.whole_recording.f2_median = 1400.0
    result.formants.per_vowel.aggregate.f2_median = 1750.0
    result.formants.per_vowel.vowel_summaries = [
        VowelClassSummary(
            vowel_class="close-front",
            count=1,
            f1_median=350.0,
            f2_median=1800.0,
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
    assert "Raw F1/F2/F3 values are shown descriptively only" in summary
