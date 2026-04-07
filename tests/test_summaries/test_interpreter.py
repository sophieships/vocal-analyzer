"""Tests for the plain-English interpreter."""

import pytest

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    PerVowelFormantAnalysis,
    PitchResult,
    VoiceQualityResult,
    VowelClassSummary,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.interpreter import (
    _hnr_clarity_suggestion,
    _percentile_text,
    _resonance_suggestion,
    _variability_suggestion,
    _voice_quality_suggestion,
    generate_summary,
    interpret_result,
)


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
                for vowel_class, f1_value, f2_value, f3_value
                in vowel_summary_templates[:vowel_summary_count]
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
            mean=pitch_median, median=pitch_median, min=pitch_median - 30,
            max=pitch_median + 30, std_dev=std_dev, range=60.0,
            percentage_voiced=0.85, std_dev_semitones=std_dev_semitones,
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


def test_interpret_returns_insights():
    result = _make_result()
    insights = interpret_result(result)
    assert len(insights) > 0
    # Should have pitch, expressiveness, dispersion/VTL, raw formant note, voice quality, HNR
    metric_names = [i.metric_name for i in insights]
    assert any("F0" in n for n in metric_names)
    assert any("Expressiveness" in n for n in metric_names)
    assert "Formant Dispersion" in metric_names
    assert "Estimated Vocal Tract Length" in metric_names
    assert "Raw Formant Display" in metric_names
    assert "Voice Quality" in metric_names
    assert "Voice Clarity (HNR)" in metric_names


def test_androgynous_pitch_classification():
    result = _make_result(pitch_median=160.0)
    insights = interpret_result(result)
    pitch_insight = next(i for i in insights if "F0" in i.metric_name)
    assert pitch_insight.classification == "androgynous"
    assert "percentile" in pitch_insight.explanation
    assert "multi-dimensional" in pitch_insight.explanation


def test_feminine_pitch_classification():
    result = _make_result(pitch_median=210.0)
    insights = interpret_result(result)
    pitch_insight = next(i for i in insights if "F0" in i.metric_name)
    assert pitch_insight.classification == "feminine"


def test_summary_includes_formant_caveat():
    result = _make_result()
    insights = interpret_result(result)
    summary = generate_summary(result, insights)
    assert "formant" in summary.lower() or "resonance" in summary.lower()


def test_summary_mentions_dual_mode_when_per_vowel_available():
    result = _make_result(include_vowel_summary=True, vowel_summary_count=3)
    insights = interpret_result(result)
    summary = generate_summary(result, insights)
    assert "whole-recording" in summary.lower()
    assert "per-vowel" in summary.lower()


def test_summary_low_voicing_warning():
    result = _make_result()
    result.pitch = PitchResult(
        mean=170.0, median=170.0, min=140.0, max=200.0,
        std_dev=30.0, range=60.0, percentage_voiced=0.3, std_dev_semitones=3.2,
    )
    insights = interpret_result(result)
    summary = generate_summary(result, insights)
    assert "30%" in summary


def test_interpret_uses_per_vowel_guidance_when_whole_recording_is_absent():
    result = _make_result(include_whole=False, include_per_vowel=True)

    insights = interpret_result(result)

    raw_formant_insight = next(i for i in insights if i.metric_name == "Raw Formant Display")
    assert "per-vowel raw formant detail only" in raw_formant_insight.explanation
    assert all(i.metric_name != "Formant Dispersion" for i in insights)


def test_interpret_skips_f3_insight_when_per_vowel_f3_is_unavailable():
    result = _make_result(include_whole=False, include_per_vowel=True, per_vowel_f3=None)

    insights = interpret_result(result)
    metric_names = [i.metric_name for i in insights]

    assert "Raw Formant Display" in metric_names
    assert "Formant Dispersion" not in metric_names
    assert "Estimated Vocal Tract Length" not in metric_names


def test_interpret_omits_formant_insights_when_formants_are_unavailable():
    result = _make_result(include_whole=False, include_per_vowel=False)

    insights = interpret_result(result)
    metric_names = [i.metric_name for i in insights]

    assert all("Formant" not in name for name in metric_names)
    assert len(insights) == 4


def test_interpret_omits_expressiveness_insight_for_legacy_results_without_semitones():
    result = _make_result(
        include_whole=False,
        include_per_vowel=False,
        std_dev_semitones=None,
    )

    insights = interpret_result(result)

    assert all(insight.metric_name != "Pitch Expressiveness" for insight in insights)


def test_interpret_reports_legacy_voice_quality_without_classifying_hnr():
    result = _make_result(spectral_tilt=None, voice_quality=None)

    insights = interpret_result(result)

    hnr_insight = next(i for i in insights if i.metric_name == "Voice Clarity (HNR)")

    assert all(i.metric_name != "Voice Quality" for i in insights)
    assert hnr_insight.classification == ""
    assert "not as a gender category" in hnr_insight.explanation


def test_summary_mentions_voice_quality_when_available():
    result = _make_result()

    summary = generate_summary(result, interpret_result(result))

    assert "voice quality is described with h1*-a3* at 2.7 db" in summary.lower()


def test_pitch_suggestion_uses_new_boundary_and_neutral_framing() -> None:
    result = _make_result(pitch_median=160.0)

    pitch_insight = next(i for i in interpret_result(result) if "F0" in i.metric_name)

    assert "above 165 hz" in pitch_insight.suggestion.lower()
    assert "42%" not in pitch_insight.suggestion
    assert "more feminine read" in pitch_insight.suggestion.lower()


def test_pitch_suggestion_androgynous_target_band_derives_from_floor() -> None:
    """The androgynous practice band should be sourced from PITCH_RANGES, not hardcoded."""
    result = _make_result(pitch_median=160.0)

    pitch_insight = next(i for i in interpret_result(result) if "F0" in i.metric_name)

    # Derived band: feminine.low + 15 = 180, feminine.low + 35 = 200
    assert "180-200 hz" in pitch_insight.suggestion.lower()
    # The previous hardcoded "175-200 Hz" coincided with the high-F0 voice
    # quality suppression threshold, so the explicit "175" string should not
    # appear in this branch any more.
    assert "175" not in pitch_insight.suggestion


def test_pitch_suggestion_for_feminine_pitch_avoids_praise_language() -> None:
    result = _make_result(pitch_median=210.0)

    pitch_insight = next(i for i in interpret_result(result) if "F0" in i.metric_name)

    assert "nice work" not in pitch_insight.suggestion.lower()
    assert "perceptual range" in pitch_insight.suggestion.lower()


def test_summary_avoids_old_progress_language() -> None:
    result = _make_result(pitch_median=210.0)

    summary = generate_summary(result, interpret_result(result))

    assert "great progress" not in summary.lower()
    assert "next focus area" not in summary.lower()


_MULTI_VOWEL_HINT_MARKER = "multi-vowel speech samples typically give"


def test_summary_adds_multi_vowel_hint_for_speech_like_recordings() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=2, duration_seconds=5.0)

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


def test_summary_suppresses_multi_vowel_hint_for_short_recordings() -> None:
    result = _make_result(include_vowel_summary=True, vowel_summary_count=1, duration_seconds=2.5)

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


def test_summary_multi_vowel_hint_triggers_at_exactly_three_seconds() -> None:
    """Boundary: duration_seconds == 3.0 with <3 vowel classes still triggers the hint."""
    result = _make_result(
        include_vowel_summary=True, vowel_summary_count=2, duration_seconds=3.0
    )

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


def test_summary_multi_vowel_hint_suppressed_just_below_three_seconds() -> None:
    """Boundary: duration_seconds == 2.999 must not trigger the hint."""
    result = _make_result(
        include_vowel_summary=True, vowel_summary_count=2, duration_seconds=2.999
    )

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


def test_summary_multi_vowel_hint_suppressed_when_three_vowel_classes() -> None:
    """Boundary: vowel_summary_count == 3 must not trigger the hint regardless of duration."""
    result = _make_result(
        include_vowel_summary=True, vowel_summary_count=3, duration_seconds=5.0
    )

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER not in summary.lower()


def test_summary_multi_vowel_hint_in_per_vowel_only_branch() -> None:
    """The per-vowel-only branch (legacy results) has its own copy of the hint."""
    result = _make_result(
        include_whole=False,
        include_per_vowel=True,
        include_vowel_summary=True,
        vowel_summary_count=1,
        duration_seconds=5.0,
    )

    summary = generate_summary(result, interpret_result(result))

    assert _MULTI_VOWEL_HINT_MARKER in summary.lower()


def test_summary_multi_vowel_hint_neutral_for_sustained_vowels() -> None:
    """The hint must acknowledge a deliberate sustained vowel, not read as a correction."""
    result = _make_result(
        include_vowel_summary=True, vowel_summary_count=1, duration_seconds=5.0
    )

    summary = generate_summary(result, interpret_result(result))

    assert "deliberate sustained vowel" in summary.lower()
    assert "still reflect what was spoken" in summary.lower()


def test_summary_mentions_unavailable_voice_quality_for_legacy_results():
    result = _make_result(spectral_tilt=None, voice_quality=None)

    summary = generate_summary(result, interpret_result(result))

    assert "voice-quality detail is unavailable" in summary.lower()


def test_summary_mentions_suppressed_high_f0_raw_voice_quality() -> None:
    result = _make_result(
        pitch_median=190.0,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )

    summary = generate_summary(result, interpret_result(result))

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

    summary = generate_summary(result, interpret_result(result))

    assert "corrected h1-h2" in summary.lower()
    assert "best-effort raw fallback" in summary.lower()


def test_summary_correction_failed_under_suppression_uses_also_failed_phrasing() -> None:
    """When suppressed, the summary must not claim a raw value is "shown"."""
    result = _make_result(
        pitch_median=190.0,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=True,
        ),
    )

    summary = generate_summary(result, interpret_result(result))

    assert "median f0 is above 175 hz" in summary.lower()
    assert "retained for compatibility" in summary.lower()
    assert "corrected h1-h2 / h1-a3 pipeline also failed" in summary.lower()
    # The normal-branch "best-effort raw fallback" phrasing would contradict
    # the suppressed-value narrative.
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
            mean=170.0, median=170.0, min=140.0,
            max=200.0, std_dev=30.0, range=60.0,
            percentage_voiced=0.85, std_dev_semitones=3.2,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0, f2_median=1600.0, f3_median=2800.0,
                num_voiced_frames=100, f4_median=3900.0,
                formant_dispersion_hz=1133.3, vtl_cm=15.44,
            ),
            per_vowel=None,
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
        voice_quality=None,
        spectral_tilt=4.8,
        measurement_warnings=[],
    )

    summary = generate_summary(result, interpret_result(result))

    assert "voice-quality detail is unavailable" in summary.lower()


def test_summary_label_matches_fallback_value_when_preferred_metric_unset():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            corrected_h1_h2_db=3.9,
            h1_a3_db=2.7,
        ),
    )

    summary = generate_summary(result, interpret_result(result))

    assert "h1*-a3* at 2.7 db" in summary.lower()


def test_voice_quality_suggestion_includes_breathiness_caution():
    suggestion = _voice_quality_suggestion(_make_result())
    assert "not recommended as a training target" in suggestion


def test_voice_quality_suggestion_adds_high_f0_caveat():
    suggestion = _voice_quality_suggestion(_make_result(pitch_median=190.0))
    assert "higher f0 values" in suggestion.lower()


def test_voice_quality_insight_is_descriptive_without_classification() -> None:
    result = _make_result()

    insights = interpret_result(result)

    voice_quality = next(i for i in insights if i.metric_name == "Voice Quality")
    assert voice_quality.classification == ""
    assert "descriptively rather than as a gender category" in voice_quality.explanation


def test_voice_quality_insight_adds_high_f0_caveat() -> None:
    result = _make_result(pitch_median=190.0)

    insights = interpret_result(result)

    voice_quality = next(i for i in insights if i.metric_name == "Voice Quality")
    assert "above 175 hz" in voice_quality.explanation.lower()


def test_voice_quality_falls_back_to_raw_h1_h2_for_legacy_results() -> None:
    result = _make_result(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(raw_h1_h2_db=4.8, preferred_metric="raw_h1_h2"),
    )

    insights = interpret_result(result)

    voice_quality = next(i for i in insights if i.metric_name == "Voice Quality")
    assert "raw h1-h2" in voice_quality.explanation.lower()
    assert voice_quality.value == 4.8


def test_interpret_includes_measurement_warning_insights() -> None:
    result = _make_result()
    result.measurement_warnings = [
        "High F0 can reduce Burg formant accuracy, so treat resonance estimates cautiously.",
    ]

    insights = interpret_result(result)

    warning = next(i for i in insights if i.metric_name == "Measurement Warning")
    assert "High F0" in warning.explanation


def test_summary_includes_measurement_warning_text() -> None:
    result = _make_result()
    result.measurement_warnings = [
        "F0 is close to F1, which increases source-filter coupling and can bias measurements.",
    ]

    summary = generate_summary(result, interpret_result(result))

    assert "measurement cautions" in summary.lower()
    assert "source-filter coupling" in summary.lower()


def test_hnr_clarity_suggestion_high_branch():
    suggestion = _hnr_clarity_suggestion(25.0)
    assert "strong harmonic clarity" in suggestion


def test_hnr_clarity_suggestion_moderate_branch():
    suggestion = _hnr_clarity_suggestion(20.0)
    assert "moderate vocal clarity" in suggestion


def test_hnr_clarity_suggestion_low_branch():
    suggestion = _hnr_clarity_suggestion(15.0)
    assert "noisy or rough" in suggestion


def test_variability_suggestion_low_branch():
    suggestion = _variability_suggestion(1.5)
    assert "fairly compact" in suggestion


def test_variability_suggestion_middle_branch():
    suggestion = _variability_suggestion(3.0)
    assert "moderately expressive" in suggestion


def test_variability_suggestion_high_branch():
    suggestion = _variability_suggestion(5.0)
    assert "quite expressive" in suggestion


def test_variability_suggestion_boundary_at_two_semitones_uses_middle_branch():
    suggestion = _variability_suggestion(2.0)
    assert "moderately expressive" in suggestion


def test_variability_suggestion_boundary_at_four_semitones_uses_high_branch():
    suggestion = _variability_suggestion(4.0)
    assert "quite expressive" in suggestion


def test_resonance_suggestion_feminine_branch():
    suggestion = _resonance_suggestion("feminine", "androgynous", vtl_cm=15.4)
    assert "reading feminine" in suggestion


def test_resonance_suggestion_pitch_ahead_branch():
    suggestion = _resonance_suggestion("masculine", "feminine", vtl_cm=17.0)
    assert "pitch is ahead of your resonance spacing" in suggestion


def test_pitch_suggestion_mentions_combined_pitch_and_resonance_effectiveness():
    result = _make_result(pitch_median=160.0)

    insights = interpret_result(result)

    pitch_insight = next(i for i in insights if "F0" in i.metric_name)
    assert "pitch and resonance" in pitch_insight.suggestion.lower()


def test_resonance_explanation_reports_continuous_position() -> None:
    result = _make_result()

    insights = interpret_result(result)

    resonance = next(i for i in insights if i.metric_name == "Formant Dispersion")
    assert "percentile" in resonance.explanation


@pytest.mark.parametrize(
    ("position", "expected_suffix"),
    [
        (0.01, "1st"),
        (0.02, "2nd"),
        (0.03, "3rd"),
        (0.04, "4th"),
        (0.11, "11th"),
        (0.12, "12th"),
        (0.13, "13th"),
        (0.21, "21st"),
        (0.50, "50th"),
    ],
)
def test_percentile_text_uses_correct_ordinal_suffix(
    position: float, expected_suffix: str
) -> None:
    text = _percentile_text(position)
    assert expected_suffix in text


def test_resonance_suggestion_androgynous_branch():
    suggestion = _resonance_suggestion("androgynous", "androgynous", vtl_cm=15.8)
    assert "androgynous range" in suggestion


def test_resonance_suggestion_masculine_branch_includes_vtl_note():
    suggestion = _resonance_suggestion("masculine", "masculine", vtl_cm=17.2)
    assert "masculine range" in suggestion
    assert "17.2 cm" in suggestion


def test_resonance_suggestion_masculine_branch_without_vtl_note():
    suggestion = _resonance_suggestion("masculine", "masculine", vtl_cm=None)
    assert "masculine range" in suggestion
    assert "cm" not in suggestion


def test_summary_reports_when_formants_are_unavailable():
    result = _make_result(include_whole=False, include_per_vowel=False)

    insights = interpret_result(result)
    summary = generate_summary(result, insights)

    assert "couldn't extract usable formant data" in summary.lower()
    assert "whole-recording formants are present" not in summary.lower()
    assert "predates whole-recording dispersion/vtl" not in summary.lower()


def test_interpret_explains_when_whole_recording_lacks_usable_dispersion():
    result = _make_result(include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = None
    result.formants.whole_recording.vtl_cm = None

    insights = interpret_result(result)

    fallback = next(i for i in insights if i.metric_name == "Resonance Classification")
    assert "fewer than 3 usable formants" in fallback.explanation
    assert fallback.classification == ""


def test_summary_explains_when_whole_recording_lacks_usable_dispersion():
    result = _make_result(include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = None
    result.formants.whole_recording.vtl_cm = None

    summary = generate_summary(result, interpret_result(result))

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

    summary = generate_summary(result, interpret_result(result))

    assert "predates whole-recording dispersion/vtl" in summary.lower()
    assert "descriptive only" in summary
    assert "couldn't extract usable formant data" not in summary.lower()
    assert "close-front (ee, ih) (feminine)" not in summary
    assert "open (ah, aa) (masculine)" not in summary
    assert "weighted by stability and duration" in summary


def test_summary_reports_both_feminine_pitch_and_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1200.0
    result.formants.whole_recording.vtl_cm = 14.58

    summary = generate_summary(result, interpret_result(result))

    assert (
        "your pitch and resonance spacing are both reading in the feminine range"
        in summary.lower()
    )


def test_summary_calls_out_when_pitch_is_ahead_of_resonance():
    result = _make_result(pitch_median=210.0, include_whole=True, include_per_vowel=False)
    assert result.formants.whole_recording is not None
    result.formants.whole_recording.formant_dispersion_hz = 1000.0
    result.formants.whole_recording.vtl_cm = 17.5

    summary = generate_summary(result, interpret_result(result))

    assert "your pitch (210 hz) is in the feminine range" in summary.lower()
    assert "resonance spacing is still reading masculine" in summary.lower()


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

    summary = generate_summary(result, interpret_result(result))

    assert "Raw F1/F2/F3 values are shown descriptively only" in summary
    assert "open (ah, aa) (masculine)" not in summary
    assert "close-front (ee, ih) (feminine)" not in summary
