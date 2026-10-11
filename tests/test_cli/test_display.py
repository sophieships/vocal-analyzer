"""Tests for terminal and Markdown reports."""

import dataclasses

import pytest

from vocal_analyzer.cli.display import (
    BAR_WIDTH,
    _render_range_bar,
    console,
    render_analysis,
    render_comparison,
    render_history,
    render_markdown,
)
from vocal_analyzer.models.profiles import (
    BUILTIN_PROFILES,
    BandOverride,
    get_profile,
    resolve_effective_profile,
)
from vocal_analyzer.models.ranges import PITCH_RANGES, MetricRanges, Range
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    MetricEvidence,
    PerVowelFormantAnalysis,
    PitchResult,
    SibilantResult,
    SpeakerSimilarityResult,
    VoiceQualityResult,
    VowelClassSummary,
    VowelSegment,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import build_metric_displays, metric_display_to_dict


def _make_result(
    pitch_median: float = 170.0,
    f2_median: float = 1600.0,
    per_vowel_f3: float | None = 2825.0,
    hnr: float = 22.0,
    spectral_tilt: float | None = 4.8,
    voice_quality: VoiceQualityResult | None = None,
    include_voice_quality: bool = True,
    std_dev: float = 30.0,
    std_dev_semitones: float | None = 3.2,
    label: str | None = None,
    include_vowel_summary: bool = False,
    sibilants: SibilantResult | None = None,
    speaker_similarity: SpeakerSimilarityResult | None = None,
) -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
            recording_date="2026-03-28T18:00:00+00:00",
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
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0,
                f2_median=f2_median,
                f3_median=2800.0,
                num_voiced_frames=100,
                f4_median=3900.0,
                formant_dispersion_hz=1133.3,
                vtl_cm=15.44,
            ),
            per_vowel=PerVowelFormantAnalysis(
                aggregate=FormantAggregate(
                    f1_median=515.0,
                    f2_median=f2_median + 75.0,
                    f3_median=per_vowel_f3,
                ),
                vowel_segments=[
                    VowelSegment(
                        start_time=0.1,
                        end_time=0.2,
                        duration=0.1,
                        f1=515.0,
                        f2=f2_median + 75.0,
                        f3=per_vowel_f3,
                        stability_score=0.9,
                        vowel_class="open",
                    ),
                ]
                if include_vowel_summary
                else [],
                vowel_summaries=[
                    VowelClassSummary(
                        vowel_class="open",
                        count=1,
                        f1_median=515.0,
                        f2_median=f2_median + 75.0,
                        f3_median=per_vowel_f3,
                        f1_std=0.0,
                        f2_std=0.0,
                    ),
                ]
                if include_vowel_summary
                else [],
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=hnr),
        sibilants=sibilants,
        speaker_similarity=speaker_similarity,
        voice_quality=(
            voice_quality
            if voice_quality is not None
            else (
                VoiceQualityResult(
                    raw_h1_h2_db=spectral_tilt,
                    corrected_h1_h2_db=3.9 if spectral_tilt is not None else None,
                    h1_a3_db=2.7 if spectral_tilt is not None else None,
                    preferred_metric="h1_a3" if spectral_tilt is not None else None,
                )
                if include_voice_quality and spectral_tilt is not None
                else None
            )
        ),
        spectral_tilt=spectral_tilt,
        timestamp="2026-03-30T12:00:00+00:00",
    )


def _render(**kwargs) -> str:
    """Helper: build result, build metrics, summarize, render markdown."""
    label = kwargs.pop("label", None)
    result = _make_result(**kwargs)
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    return render_markdown(result, summary, label=label, metrics=metrics)


def test_render_markdown_with_label():
    md = _render(label="week 3 practice")
    assert "week 3 practice" in md


def test_render_markdown_without_label():
    md = _render()
    # Header should end with the recording date, no trailing label text
    header_line = md.split("\n")[0]
    assert header_line == "# Voice Analysis — 2026.03.28"


def test_render_markdown_metadata():
    md = _render()
    assert "`/tmp/test.wav`" in md
    assert "**Recorded:** 2026-03-28" in md
    assert "**Analyzed:** 2026-03-30" in md
    assert "**Goal:** Feminine reference" in md
    assert "44100 Hz" in md
    assert "5.0s" in md
    assert "85%" in md


def test_render_markdown_shows_active_goal_profile():
    """Markdown header must reflect non-default profiles for shareable reports."""
    result = _make_result()
    result.goal_profile = "masculine_reference"
    metrics = build_metric_displays(result)
    md = render_markdown(result, "summary", label=None, metrics=metrics)
    assert "**Goal:** Masculine reference" in md


def test_render_markdown_metrics_table():
    md = _render()
    assert "| Metric | Value | Classification |" in md
    assert "170.0 Hz" in md  # pitch median
    assert "1600.0 Hz" in md  # F2 median
    assert "Pitch Expressiveness" not in md.split("## Detailed Results")[0]


def test_render_markdown_skips_unavailable_spectral_tilt_in_metrics_table():
    md = _render(spectral_tilt=None)

    assert "Spectral Tilt (H1-H2)" not in md.split("## Detailed Results")[0]


def test_render_markdown_detailed_results():
    md = _render()
    assert "## Detailed Results" in md
    assert "### Pitch (F0)" in md
    assert "**Mean:** 170.0 Hz" in md
    assert "**Median:** 170.0 Hz" in md
    assert "**Pitch expressiveness:** 3.2 ST" in md
    assert "### Whole-Recording Formants" in md
    assert "### Per-Vowel Formants" in md
    assert "**F2 median:** 1600.0 Hz" in md
    assert "**Formant dispersion:** 1133.3 Hz" in md
    assert "**Estimated VTL:** 15.44 cm" in md
    assert "### Voice Quality" in md
    assert "**H1*-A3*:** 2.7 dB" in md
    assert "**HNR:** 22.0 dB" in md


def test_render_markdown_shows_sibilant_section_when_present():
    md = _render(
        sibilants=SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
        )
    )

    assert "### Sibilant-Like Fricatives" in md
    assert "**CoG:** 7234 Hz" in md
    assert "**Spread:** 918 Hz" in md
    assert "**Skewness:** 0.310" in md
    assert "**Kurtosis:** 2.840" in md
    assert "**Coverage:** 4 segments, 0.320 s (energy)" in md


def test_render_markdown_omits_sibilant_section_when_absent():
    md = _render()

    assert "### Sibilant-Like Fricatives" not in md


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


def test_render_markdown_shows_speaker_similarity_when_present():
    md = _render(speaker_similarity=_speaker_similarity())

    assert "### Speaker Similarity (Descriptive Cue)" in md
    assert "**Cosine similarity:** 0.842" in md
    assert "`my_target`" in md
    assert "wespeaker_voxceleb_resnet34@LM" in md
    assert "not speaker verification" in md.lower()
    assert "judgement" in md.lower()


def test_render_markdown_omits_speaker_similarity_when_absent():
    md = _render()

    assert "Speaker Similarity" not in md


def test_render_analysis_shows_speaker_similarity_cue(capsys):
    from vocal_analyzer.cli.display import render_analysis

    result = _make_result(speaker_similarity=_speaker_similarity())
    summary = generate_summary(result)
    metrics = build_metric_displays(result)

    render_analysis(result, summary, metrics=metrics)
    captured = capsys.readouterr()

    assert "Speaker Similarity" in captured.out
    assert "cosine 0.842" in captured.out
    assert "my_target" in captured.out
    assert "wespeaker_voxceleb_resnet34@LM" in captured.out
    assert "not speaker verification" in captured.out.lower()


def test_render_analysis_omits_speaker_similarity_when_absent(capsys):
    from vocal_analyzer.cli.display import render_analysis

    result = _make_result()
    summary = generate_summary(result)
    metrics = build_metric_displays(result)

    render_analysis(result, summary, metrics=metrics)
    captured = capsys.readouterr()

    assert "Speaker Similarity" not in captured.out


def test_render_markdown_uses_legacy_spectral_tilt_fallback_when_voice_quality_missing():
    md = _render(spectral_tilt=4.8, include_voice_quality=False)

    assert "**Spectral tilt (H1-H2):** 4.8 dB" in md


def test_render_markdown_notes_suppressed_high_f0_raw_voice_quality():
    md = _render(
        pitch_median=190.0,
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )

    assert "**Voice quality:** no preferred metric above 175 Hz" in md
    assert "retained at 4.8 dB for compatibility" in md


def test_render_markdown_notes_correction_failed_voice_quality():
    md = _render(
        pitch_median=150.0,
        spectral_tilt=4.2,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.2,
            preferred_metric="raw_h1_h2",
            correction_failed=True,
        ),
    )

    assert "**raw H1-H2:** 4.2 dB" in md
    assert "Corrected H1-H2 / H1-A3 pipeline failed" in md
    assert "raw H1-H2 fallback" in md


def test_render_markdown_shows_perturbation_measures():
    md = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            jitter_local_percent=0.42,
            shimmer_local_percent=3.25,
        ),
    )

    assert "**Local jitter:** 0.420%" in md
    assert "**Local shimmer:** 3.250%" in md


def test_render_markdown_low_sr_voice_quality_labeled_skipped():
    result = _make_result(spectral_tilt=None, include_voice_quality=False)
    result.audio_info.sample_rate = 12_000
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    md = render_markdown(result, summary, metrics=metrics)

    assert "skipped — sample rate below 16 kHz" in md
    assert "unavailable in this saved result" not in md.split("### Voice Quality")[1].split("##")[0]


def test_render_markdown_combines_suppressed_and_correction_failed_notes():
    md = _render(
        pitch_median=190.0,
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=True,
        ),
    )

    assert "**Voice quality:** no preferred metric above 175 Hz" in md
    assert "retained at 4.8 dB for compatibility" in md
    assert "corrected H1-H2 / H1-A3 pipeline also failed" in md
    assert "showing raw H1-H2 fallback" not in md


def test_render_markdown_legacy_pitch_expressiveness_fallback():
    md = _render(std_dev_semitones=None)

    assert "**Pitch expressiveness:** unavailable in this saved result" in md


def test_render_analysis_annotates_primary_metric_with_low_confidence():
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(confidence="low", reasons=["high_f0_burg_instability"]),
    }
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()
    assert "(low confidence)" in output


def test_render_analysis_omits_confidence_annotation_when_all_high():
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(confidence="high"),
    }
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()
    assert "confidence)" not in output


def test_render_analysis_shows_f0_distribution_when_percentiles_present():
    result = _make_result()
    result.pitch.p5_hz = 140.0
    result.pitch.p25_hz = 155.0
    result.pitch.p75_hz = 185.0
    result.pitch.p95_hz = 210.0
    result.pitch.iqr_hz = 30.0
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary)

    output = capture.get()
    assert "F0 Distribution" in output
    assert "140 / 170 / 210 Hz" in output
    assert "(IQR 30 Hz)" in output


def test_render_analysis_shows_coherence_section_when_record_present():
    from vocal_analyzer.models.results import F0TiltCoherence

    result = _make_result()
    result.f0_tilt_coherence = F0TiltCoherence(score=0.82, classification="matched")
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "Coherence" in output
    assert "F0 / Spectral-Tilt Coherence" in output
    assert "matched (0.82)" in output


def test_render_analysis_omits_coherence_section_when_record_absent():
    result = _make_result()
    assert result.f0_tilt_coherence is None
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "F0 / Spectral-Tilt Coherence" not in output


def test_render_analysis_shows_ltas_line_when_measures_populated():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            alpha_ratio_db=-12.4,
            hammarberg_index_db=18.7,
            spectral_slope_db_per_oct=-7.3,
        )
    )
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "LTAS:" in output
    assert "alpha -12.4 dB" in output
    assert "Hammarberg 18.7 dB" in output
    assert "slope -7.3 dB/oct" in output


def test_render_analysis_shows_perturbation_line_when_measures_populated():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            jitter_local_percent=0.42,
            shimmer_local_percent=3.25,
        )
    )
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "Perturbation:" in output
    assert "jitter 0.420%" in output
    assert "shimmer 3.250%" in output


def test_render_analysis_shows_sibilant_line_when_present():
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
    result.metric_evidence["sibilants"] = MetricEvidence(
        confidence="moderate", reasons=["heuristic_detector"]
    )
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary)

    output = capture.get()
    assert "Sibilant-Like Fricatives" in output
    assert "CoG 7234 Hz" in output
    assert "spread 918 Hz" in output
    assert "4 segment" in output
    assert "(energy)" in output
    assert "moderate confidence" in output


def test_render_analysis_omits_sibilant_line_when_absent():
    result = _make_result()
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary)

    assert "Sibilant-Like Fricatives" not in capture.get()


def test_render_analysis_omits_ltas_line_when_no_measures_populated():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
        )
    )
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "LTAS:" not in output


def test_render_analysis_partial_ltas_only_shows_populated_parts():
    result = _make_result(
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            alpha_ratio_db=-12.4,
            # hammarberg + slope absent
        )
    )
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "alpha -12.4 dB" in output
    assert "Hammarberg" not in output
    assert "slope" not in output


def test_render_analysis_coherence_shows_confidence_suffix_when_low():
    from vocal_analyzer.models.results import F0TiltCoherence, MetricEvidence

    result = _make_result()
    result.f0_tilt_coherence = F0TiltCoherence(score=0.5, classification="neutral")
    result.metric_evidence["f0_tilt_coherence"] = MetricEvidence(
        confidence="low", reasons=["low_snr"]
    )
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "low confidence" in output


def test_render_analysis_shows_alternate_goal_profile_in_header():
    result = _make_result()
    result.goal_profile = "masculine_reference"
    summary = generate_summary(result)
    with console.capture() as capture:
        render_analysis(result, summary)
    output = capture.get()
    assert "Goal: Masculine reference" in output


def test_render_analysis_omits_f0_distribution_when_percentiles_missing():
    result = _make_result()
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary)

    output = capture.get()
    assert "F0 Distribution" not in output


def test_render_analysis_voice_quality_row_with_high_f0_suppression():
    result = _make_result(
        pitch_median=190.0,
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()

    assert "Voice Quality" in output
    assert "no preferred metric above 175 Hz" in output
    assert "Raw H1-H2 retained at 4.8 dB for compatibility." in output


def test_render_analysis_voice_quality_row_with_correction_failed():
    result = _make_result(
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.2,
            preferred_metric="raw_h1_h2",
            correction_failed=True,
        ),
    )
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()

    assert "Voice Quality" in output
    assert "4.2 dB" in output
    assert "Corrected H1-H2 / H1-A3 pipeline failed" in output
    assert "showing raw H1-H2 fallback" in output


def test_render_analysis_voice_quality_row_at_low_sample_rate():
    result = _make_result(spectral_tilt=None, include_voice_quality=False)
    result.audio_info.sample_rate = 12_000
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()
    normalized = " ".join(output.split())

    assert "Voice Quality" in normalized
    assert "skipped — sample rate below 16 kHz" in normalized
    # The render_analysis path should not fall back to the generic "unavailable"
    # placeholder when the low-SR skip row applies.
    assert "Voice quality unavailable" not in normalized


def test_render_analysis_voice_quality_row_with_correction_failed_and_suppression():
    result = _make_result(
        pitch_median=190.0,
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=True,
        ),
    )
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    with console.capture() as capture:
        render_analysis(result, summary, metrics=metrics)

    output = capture.get()
    # The combined note may wrap at the terminal width, so collapse all
    # whitespace before checking for the expected phrases.
    normalized = " ".join(output.split())

    assert "no preferred metric above 175 Hz" in normalized
    assert "Raw H1-H2 retained at 4.8 dB for compatibility." in normalized
    assert "corrected H1-H2 / H1-A3 pipeline also failed" in normalized
    # Must not claim a raw fallback value is being shown — there isn't one.
    assert "showing raw H1-H2 fallback" not in normalized


def test_render_markdown_summary():
    result = _make_result()
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    md = render_markdown(result, summary, metrics=metrics)
    assert "## Summary" in md
    # The report ends with the data-only summary paragraph, verbatim.
    assert md.split("## Summary")[1].strip() == summary.strip()


def test_render_markdown_populated_per_vowel_table():
    md = _render(include_vowel_summary=True)

    assert "| Vowel Class | Count | F1 | F2 | F3 |" in md
    assert "| open (ah, aa) | 1 | 515 Hz | 1675 Hz | 2825 Hz |" in md
    assert "*1 vowel segment detected, formants weighted by stability and duration.*" in md


def test_render_markdown_marks_missing_per_vowel_f3_unavailable():
    md = _render(include_vowel_summary=True, per_vowel_f3=None)

    assert "- **Aggregate F3:** unavailable" in md
    assert "| open (ah, aa) | 1 | 515 Hz | 1675 Hz | unavailable |" in md
    assert "- **Aggregate F3:** 0.0 Hz" not in md
    assert "| open (ah, aa) | 1 | 515 Hz | 1675 Hz | 0 Hz |" not in md


def test_render_comparison_marks_missing_formants_unavailable():
    result_with_formants = _make_result(include_vowel_summary=True)
    result_without_formants = AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/missing.wav",
        ),
        pitch=PitchResult(
            mean=170.0,
            median=170.0,
            min=140.0,
            max=200.0,
            std_dev=30.0,
            range=60.0,
            percentage_voiced=0.85,
            std_dev_semitones=None,
        ),
        formants=FormantResult(),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
        timestamp="2026-03-30T12:00:00+00:00",
    )

    with console.capture() as capture:
        render_comparison("missing", result_without_formants, "present", result_with_formants)

    output = capture.get()

    assert "F2 median" in output
    assert "N/A" in output
    assert "+1600.0 Hz" not in output
    assert "+2800.0 Hz" not in output


def test_render_comparison_marks_missing_per_vowel_f3_unavailable():
    left = _make_result(include_vowel_summary=True, per_vowel_f3=None)
    left.formants.whole_recording = None
    right = _make_result(include_vowel_summary=True, per_vowel_f3=2825.0)
    right.formants.whole_recording = None

    with console.capture() as capture:
        render_comparison("left", left, "right", right)

    output = capture.get()

    assert "F3 median" in output
    assert "unavailable" in output
    assert "+2825.0 Hz" not in output


def test_render_comparison_shows_descriptive_vtl_change():
    left = _make_result()
    right = _make_result()
    left.formants.whole_recording = WholeRecordingFormantAnalysis(
        f1_median=500.0,
        f2_median=1600.0,
        f3_median=2800.0,
        num_voiced_frames=100,
        f4_median=3900.0,
        formant_dispersion_hz=1029.4,
        vtl_cm=17.0,
    )
    right.formants.whole_recording = WholeRecordingFormantAnalysis(
        f1_median=500.0,
        f2_median=1600.0,
        f3_median=2800.0,
        num_voiced_frames=100,
        f4_median=3900.0,
        formant_dispersion_hz=1166.7,
        vtl_cm=15.0,
    )

    with console.capture() as capture:
        render_comparison("before", left, "after", right)

    output = capture.get()

    assert "Estimated VTL" in output
    assert "▼ -2.0 cm" in output


def test_render_history_handles_missing_spectral_tilt() -> None:
    sessions = [
        {
            "date": "2026-03-30",
            "label": "legacy",
            "pitch_median": 170.0,
            "formant_dispersion_hz": 1133.3,
            "hnr": 22.0,
        }
    ]

    with console.capture() as capture:
        render_history(sessions)

    output = capture.get()

    assert "Session History" in output
    assert "legacy" in output
    assert "unava" in output


def test_render_comparison_shows_spectral_tilt_delta() -> None:
    left = _make_result(spectral_tilt=2.0)
    right = _make_result(spectral_tilt=5.0)

    with console.capture() as capture:
        render_comparison("before", left, "after", right)

    output = capture.get()

    assert "Spectral Tilt" in output
    assert "▲ +3.0 dB" in output


def test_render_comparison_marks_suppressed_spectral_tilt_unavailable() -> None:
    """Compare view must not render a numeric delta when raw H1-H2 was suppressed."""
    left = _make_result(
        pitch_median=190.0,
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )
    right = _make_result(
        pitch_median=195.0,
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=5.2,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )

    with console.capture() as capture:
        render_comparison("before", left, "after", right)

    output = capture.get()

    assert "Spectral Tilt" in output
    tilt_line = next(line for line in output.splitlines() if "Spectral Tilt" in line)
    assert "N/A" in tilt_line
    assert "▲" not in tilt_line and "▼" not in tilt_line


# --- robustness: malformed dates and range-bar clamping ---------------------


def test_render_markdown_tolerates_malformed_timestamp() -> None:
    """A malformed stored timestamp must not crash the markdown render."""
    result = dataclasses.replace(_make_result(), timestamp="corrupted-timestamp")
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    md = render_markdown(result, summary, metrics=metrics)

    assert "corrupted-timestamp" in md


def test_render_analysis_tolerates_malformed_timestamp(capsys) -> None:
    """A malformed stored timestamp must not crash the terminal render."""
    result = dataclasses.replace(_make_result(), timestamp="corrupted-timestamp")

    render_analysis(result, "summary text")

    assert "corrupted-timestamp" in capsys.readouterr().out


def test_render_range_bar_stays_bar_width_on_degenerate_split() -> None:
    """A near-degenerate band split must still render exactly BAR_WIDTH chars.

    Masculine covers ~99% of the span (rounding to the full bar) and
    androgynous is a sliver floored to 1 char: uncapped, masc+andro would
    exceed BAR_WIDTH and render an over-wide bar with a negative feminine
    remainder.
    """
    ranges = MetricRanges(
        metric_name="Test",
        unit="Hz",
        masculine=Range(label="masculine", low=0.0, high=99.0),
        androgynous=Range(label="androgynous", low=99.0, high=99.5),
        feminine=Range(label="feminine", low=99.5, high=100.0),
    )

    bar = _render_range_bar(50.0, ranges)

    assert len(bar.plain) == BAR_WIDTH


def test_render_analysis_hides_band_language_when_classification_off(capsys, monkeypatch) -> None:
    """Hidden-classification metrics render values but no band legend/labels."""
    from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile

    # Widen the shared console so the metrics table's value cell isn't
    # ellipsized at the 80-col non-TTY fallback width.
    monkeypatch.setattr(console, "_width", 200, raising=False)
    result = _make_result()
    hidden_profile = resolve_effective_profile(
        get_profile(result.goal_profile), show_classification=False
    )
    metrics = build_metric_displays(result, goal_profile=hidden_profile)

    render_analysis(result, "summary text", metrics=metrics)

    out = capsys.readouterr().out
    assert "Reference bands" not in out
    assert "170.0" in out


def test_render_analysis_shows_band_legend_when_classification_on(capsys) -> None:
    """Default profile still renders the reference-band legend."""
    result = _make_result()

    render_analysis(result, "summary text", metrics=build_metric_displays(result))

    assert "Reference bands" in capsys.readouterr().out


@pytest.mark.parametrize("key", BUILTIN_PROFILES)
@pytest.mark.parametrize("coding", [True, False])
@pytest.mark.parametrize("custom", [True, False])
def test_presentation_matrix_across_cli_and_json(key, coding, custom):
    profile = resolve_effective_profile(
        get_profile(key),
        {"pitch": BandOverride(150, 220)} if custom else {},
        show_classification=coding,
    )
    band = profile.target_bands.get("pitch")
    values = [152] if band is None else [band.low - 0.01, band.low, band.high, band.high + 0.01]
    for value in values:
        result = _make_result(pitch_median=value)
        result.goal_profile = key
        metrics = build_metric_displays(result, goal_profile=profile)
        pitch = next(m for m in metrics if m.key == "f0")
        payload = metric_display_to_dict(pitch)
        assert payload["classification"] == (
            PITCH_RANGES.classify(value) if profile.classify_metrics else ""
        )
        assert pitch.extras["target_state"] == profile.target_state("pitch", value)
        summary = generate_summary(result, profile=profile)
        with console.capture() as capture:
            render_analysis(result, summary, metrics=metrics)
            render_comparison("before", _make_result(250), "after", result, goal_profile=profile)
            render_history(
                [{"date": "2026-09-19", "pitch_median": value, "hnr": 20}], goal_profile=profile
            )
        if not profile.classify_metrics:
            output = capture.get().lower()
            assert all(word not in output for word in ("masculine", "feminine", "androgynous"))


def test_masculine_comparison_progress_is_green(monkeypatch):
    printed = []
    monkeypatch.setattr(console, "print", lambda value=None: printed.append(value))
    render_comparison(
        "before",
        _make_result(200),
        "after",
        _make_result(120),
        goal_profile=get_profile("masculine_reference"),
    )
    table = next(item for item in printed if hasattr(item, "columns"))
    assert "[green]▼" in next(iter(table.columns[3]._cells))


def test_pitch_range_matches_registry_in_all_reports():
    from vocal_analyzer.cli.html_report import render_html

    result = _make_result()
    result.pitch.min = 123.45
    result.pitch.max = 234.56
    value = next(m.formatted_value for m in build_metric_displays(result) if m.key == "pitch_range")
    assert value == "123-235 Hz"
    assert f"**Range:** {value}" in render_markdown(result, "summary")
    assert f"<dt>Range</dt><dd>{value}</dd>" in render_html(result, "summary")


def _comparison_rows(left: AnalysisResult, right: AnalysisResult) -> dict[str, str]:
    """Render a comparison and return each metric row's text keyed by its metric name."""
    with console.capture() as capture:
        render_comparison("before", left, "after", right)
    rows: dict[str, str] = {}
    for line in capture.get().splitlines():
        for name in (
            "Pitch (F0 median)",
            "Formant Dispersion",
            "F1 median",
            "F2 median",
            "F3 median",
            "HNR",
            "Spectral Tilt",
            "CPPS",
        ):
            if name in line:
                rows[name] = line
    return rows


def test_render_comparison_ignores_method_change_in_an_undisplayed_field() -> None:
    left = _make_result()
    right = _make_result()
    left.analysis_method_version = {"corrected_h1_h2_db": "1"}
    right.analysis_method_version = {"corrected_h1_h2_db": "2"}

    with console.capture() as capture:
        render_comparison("before", left, "after", right)
    output = capture.get()

    assert "Method" not in output
    assert "Analysis method" not in output
    assert "corrected_h1_h2_db" not in output


def test_render_comparison_marks_per_vowel_formant_method_change_on_formant_rows_only() -> None:
    left = _make_result()
    right = _make_result()
    left.formants.whole_recording = None
    right.formants.whole_recording = None
    right.analysis_method_version = {
        f"formants.per_vowel.aggregate.f{i}_median": "4" for i in (1, 2, 3)
    }

    rows = _comparison_rows(left, right)

    # The Change column wraps the mark onto two lines at the default 80-column width.
    assert [name for name, line in rows.items() if "Method" in line] == [
        "F1 median",
        "F2 median",
        "F3 median",
    ]


def test_render_history_marks_only_the_column_whose_method_changed() -> None:
    sessions = [
        {
            "date": "2026-10-02",
            "label": "newer",
            "pitch_median": 180.0,
            "formant_dispersion_hz": 1150.0,
            "spectral_tilt": 4.0,
            "hnr": 21.0,
            "analysis_method_version": {"formants.formant_dispersion_hz": "2"},
        },
        {
            "date": "2026-10-01",
            "label": "older",
            "pitch_median": 170.0,
            "formant_dispersion_hz": 1130.0,
            "spectral_tilt": 4.5,
            "hnr": 22.0,
            "analysis_method_version": "1",
        },
    ]

    with console.capture() as capture:
        render_history(sessions)
    output = capture.get()
    older_row = next(line for line in output.splitlines() if "older" in line)
    newer_row = next(line for line in output.splitlines() if "newer" in line)

    assert "1130 Hz*" in older_row
    assert older_row.count("*") == 1
    assert "*" not in newer_row
    assert "Analysis method differs from the row above." in output


def test_render_history_without_method_changes_prints_no_footnote() -> None:
    session = {
        "date": "2026-10-01",
        "label": "same",
        "pitch_median": 170.0,
        "formant_dispersion_hz": 1130.0,
        "spectral_tilt": 4.5,
        "hnr": 22.0,
        "analysis_method_version": {"corrected_h1_h2_db": "2"},
    }

    with console.capture() as capture:
        render_history([session, {**session, "analysis_method_version": "1"}])
    output = capture.get()

    assert "*" not in output
    assert "Analysis method" not in output
