"""Tests for the HTML report renderer."""

import re
from html.parser import HTMLParser
from pathlib import Path

from vocal_analyzer.cli.analyze_cmd import _derive_html_path
from vocal_analyzer.cli.html_report import (
    _svg_gauge,
    _svg_radar,
    _svg_spectrum_bar,
    render_html,
)
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
)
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
from vocal_analyzer.summaries.metric_registry import build_metric_displays
from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_bars_svg as _svg_vowel_bars,
)
from vocal_analyzer.visualizations.vowel_charts import (
    render_vowel_space_svg as _svg_vowel_space,
)


def _make_result(
    include_vowel_data: bool = True,
    per_vowel_f3: float | None = 2825.0,
    std_dev_semitones: float | None = 3.2,
    spectral_tilt: float | None = 4.8,
    voice_quality: VoiceQualityResult | None = None,
    include_voice_quality: bool = True,
    include_per_vowel: bool = True,
    sibilants: SibilantResult | None = None,
    speaker_similarity: SpeakerSimilarityResult | None = None,
) -> AnalysisResult:
    vowel_segments = []
    vowel_summaries = []
    if include_vowel_data:
        vowel_segments = [
            VowelSegment(
                start_time=0.1,
                end_time=0.2,
                duration=0.1,
                f1=515.0,
                f2=1675.0,
                f3=per_vowel_f3,
                stability_score=0.9,
                vowel_class="open",
            ),
            VowelSegment(
                start_time=0.3,
                end_time=0.4,
                duration=0.1,
                f1=330.0,
                f2=2100.0,
                f3=2800.0,
                stability_score=0.85,
                vowel_class="close-front",
            ),
        ]
        vowel_summaries = [
            VowelClassSummary(
                vowel_class="open",
                count=1,
                f1_median=515.0,
                f2_median=1675.0,
                f3_median=per_vowel_f3,
                f1_std=0.0,
                f2_std=0.0,
            ),
            VowelClassSummary(
                vowel_class="close-front",
                count=1,
                f1_median=330.0,
                f2_median=2100.0,
                f3_median=2800.0,
                f1_std=0.0,
                f2_std=0.0,
            ),
        ]

    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
            recording_date="2026-03-28T18:00:00+00:00",
        ),
        pitch=PitchResult(
            mean=170.0,
            median=170.0,
            min=140.0,
            max=200.0,
            std_dev=30.0,
            range=60.0,
            percentage_voiced=0.85,
            std_dev_semitones=std_dev_semitones,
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
            per_vowel=(
                PerVowelFormantAnalysis(
                    aggregate=FormantAggregate(
                        f1_median=515.0,
                        f2_median=1675.0,
                        f3_median=per_vowel_f3,
                    ),
                    vowel_segments=vowel_segments,
                    vowel_summaries=vowel_summaries,
                )
                if include_per_vowel
                else None
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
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
    result = _make_result(**kwargs)
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    return render_html(result, summary, metrics=metrics)


def test_html_renders_confidence_badge_when_primary_metric_is_low() -> None:
    result = _make_result()
    result.metric_evidence = {
        "resonance": MetricEvidence(confidence="low", reasons=["high_f0_burg_instability"]),
    }
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "[low confidence]" in html
    assert "confidence-badge" in html


def test_html_omits_confidence_badge_when_all_metrics_high() -> None:
    result = _make_result()
    result.metric_evidence = {
        "pitch": MetricEvidence(confidence="high"),
        "resonance": MetricEvidence(confidence="high"),
    }
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "confidence]" not in html


# ── Structure tests ─────────────────────────────────────────────────────


def test_html_is_well_formed():
    html = _render()

    class _Validator(HTMLParser):
        def __init__(self):
            super().__init__()
            self.errors: list[str] = []

        def handle_starttag(self, tag, attrs):
            pass

        def handle_endtag(self, tag):
            pass

    v = _Validator()
    v.feed(html)
    assert not v.errors


def test_html_contains_doctype_and_structure():
    html = _render()
    assert html.startswith("<!DOCTYPE html>")
    assert "<html" in html
    assert "<head>" in html
    assert "<body>" in html
    assert "</html>" in html


def test_html_has_inline_css_no_external_links():
    html = _render()
    assert "<style>" in html
    assert '<link rel="stylesheet"' not in html
    assert "<script src=" not in html


def test_html_contains_no_external_urls():
    html = _render()
    # An xmlns attribute is a namespace identifier, not a fetched URL —
    # browsers don't issue a network request for it. Strip any
    # `xmlns(:prefix)?="http..."` declaration before checking so the
    # report can still ship inline SVGs (and any future XML namespace
    # like `xmlns:xlink`) without tripping the offline-only assertion.
    # Sanity-check that the sanitiser actually matched the SVG namespace
    # we know is present, so a regex regression can't silently let real
    # http:// URLs through.
    assert 'xmlns="http://www.w3.org/2000/svg"' in html
    sanitized = re.sub(r'\sxmlns(:\w+)?="https?://[^"]*"', "", html)
    assert "https://" not in sanitized
    assert "http://" not in sanitized


# ── Content tests ───────────────────────────────────────────────────────


def test_html_contains_both_dates():
    html = _render()
    assert "2026-03-28" in html  # recording date
    assert "2026-03-30" in html  # analysis date


def test_html_title_uses_recording_date():
    html = _render()
    assert "2026.03.28" in html


def test_html_contains_file_path():
    html = _render()
    assert "/tmp/test.wav" in html


def test_html_contains_metric_values():
    html = _render()
    assert "170.0" in html  # pitch median
    assert "1600.0" in html  # F2 median
    assert "1133.3" in html  # formant dispersion
    assert "2.7" in html  # preferred voice-quality metric
    assert "22.0" in html  # HNR


def test_html_header_includes_default_goal_profile():
    html = _render()
    assert "Goal: Feminine reference" in html


def test_html_header_reflects_alternate_goal_profile():
    """A non-default profile must appear in the HTML header."""
    result = _make_result()
    result.goal_profile = "masculine_reference"
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "Goal: Masculine reference" in html


def test_html_renders_coherence_section_when_record_present():
    from vocal_analyzer.models.results import F0TiltCoherence

    result = _make_result()
    result.f0_tilt_coherence = F0TiltCoherence(score=0.82, classification="matched")
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "<h2>Coherence</h2>" in html
    assert "F0 / Spectral-Tilt Coherence" in html
    assert "matched (0.82)" in html


def test_html_omits_coherence_section_when_record_absent():
    result = _make_result()
    assert result.f0_tilt_coherence is None
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "<h2>Coherence</h2>" not in html


def test_html_tracking_only_profile_shows_goal_label():
    result = _make_result()
    result.goal_profile = "custom_tracking_only"
    metrics = build_metric_displays(result)
    summary = generate_summary(result)
    html = render_html(result, summary, metrics=metrics)
    assert "Goal: Tracking only (no target)" in html


def test_html_contains_summary_panel_without_coaching_section():
    html = _render()
    # Data-only summary panel still renders.
    assert "<h3>Summary</h3>" in html
    # Coaching "Insights & Suggestions" header is gone in the dashboard
    # redesign — the data is still in the gauges/spectrum/detail sections.
    assert "Insights &amp; Suggestions" not in html
    # No per-metric blockquote insight cards either.
    assert '<div class="insight">' not in html
    assert "<blockquote>" not in html


def test_html_contains_detailed_results():
    html = _render()
    assert "Pitch (F0)" in html
    assert "Pitch expressiveness" in html
    assert "Whole-Recording Formants" in html
    assert "Formant dispersion" in html
    assert "Estimated VTL" in html
    assert "Voice Quality" in html


def test_html_uses_legacy_spectral_tilt_fallback_when_voice_quality_missing():
    html = _render(spectral_tilt=4.8, include_voice_quality=False)

    assert "Spectral tilt (H1-H2)" in html
    assert "4.8 dB" in html


def test_html_notes_suppressed_high_f0_raw_voice_quality():
    html = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
        ),
    )

    assert "no preferred metric above 175 Hz" in html
    assert "retained at 4.8 dB for compatibility" in html


def test_html_notes_correction_failed_voice_quality():
    html = _render(
        spectral_tilt=4.2,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.2,
            preferred_metric="raw_h1_h2",
            correction_failed=True,
        ),
    )

    assert "raw H1-H2" in html
    assert "4.2 dB" in html
    assert "Corrected H1-H2 / H1-A3 pipeline failed" in html
    assert "raw H1-H2 fallback" in html


def test_html_low_sr_voice_quality_labeled_skipped():
    result = _make_result(spectral_tilt=None, include_voice_quality=False)
    result.audio_info.sample_rate = 12_000
    metrics = build_metric_displays(result)
    summary = generate_summary(result)

    html = render_html(result, summary, metrics=metrics)

    assert "skipped \u2014 sample rate below 16 kHz" in html
    # Slice the Voice Quality block from the detailed measurements section
    # only — splitting on the data-only Summary panel keeps us out of the
    # narrative summary that lives below it.
    voice_quality_block = html.split("Voice Quality")[1]
    detail_section = voice_quality_block.split("<h3>Summary</h3>")[0]
    assert "unavailable in this saved result" not in detail_section


def test_html_combines_suppressed_and_correction_failed_notes():
    html = _render(
        spectral_tilt=None,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            raw_h1_h2_suppressed_at_high_f0=True,
            correction_failed=True,
        ),
    )

    assert "no preferred metric above 175 Hz" in html
    assert "retained at 4.8 dB for compatibility" in html
    assert "corrected H1-H2 / H1-A3 pipeline also failed" in html
    assert "showing raw H1-H2 fallback" not in html


def test_html_renders_ltas_rows_in_voice_quality_dl_when_present():
    html = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            alpha_ratio_db=-12.4,
            hammarberg_index_db=18.7,
            spectral_slope_db_per_oct=-7.3,
        ),
    )
    assert "<dt>Alpha ratio (LTAS)</dt><dd>-12.4 dB</dd>" in html
    assert "<dt>Hammarberg index</dt><dd>18.7 dB</dd>" in html
    assert "<dt>Spectral slope</dt><dd>-7.3 dB/oct</dd>" in html


def test_html_renders_perturbation_rows_in_voice_quality_dl_when_present():
    html = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            jitter_local_percent=0.42,
            shimmer_local_percent=3.25,
        ),
    )
    assert "<dt>Local jitter</dt><dd>0.420%</dd>" in html
    assert "<dt>Local shimmer</dt><dd>3.250%</dd>" in html


def test_html_omits_ltas_rows_when_fields_absent():
    html = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
        ),
    )
    assert "Alpha ratio (LTAS)" not in html
    assert "Hammarberg index" not in html
    assert "Spectral slope" not in html


def test_html_partial_ltas_renders_only_populated_rows():
    html = _render(
        spectral_tilt=4.8,
        voice_quality=VoiceQualityResult(
            raw_h1_h2_db=4.8,
            preferred_metric="raw_h1_h2",
            alpha_ratio_db=-12.4,
            # hammarberg + slope absent
        ),
    )
    assert "Alpha ratio (LTAS)" in html
    assert "Hammarberg index" not in html
    assert "Spectral slope" not in html


def test_html_renders_sibilant_rows_when_present():
    html = _render(
        sibilants=SibilantResult(
            center_of_gravity_hz=7234.5,
            spread_hz=918.2,
            skewness=0.31,
            kurtosis=2.84,
            segment_count=4,
            total_duration_s=0.32,
        )
    )

    assert "<h3>Sibilant-Like Fricatives</h3>" in html
    assert "<dt>Center of gravity</dt><dd>7234 Hz</dd>" in html
    assert "<dt>Spread</dt><dd>918 Hz</dd>" in html
    assert "<dt>Skewness</dt><dd>0.310</dd>" in html
    assert "<dt>Kurtosis</dt><dd>2.840</dd>" in html
    assert "<dt>Coverage</dt><dd>4 segments, 0.320 s (energy)</dd>" in html


def test_html_omits_sibilant_rows_when_absent():
    html = _render()

    assert "Sibilant-Like Fricatives" not in html
    assert "Center of gravity" not in html


def test_html_renders_speaker_similarity_when_present():
    html = _render(
        speaker_similarity=SpeakerSimilarityResult(
            cosine_similarity=0.842,
            reference_name="my_target",
            embedding_model_name="wespeaker_voxceleb_resnet34",
            embedding_model_version="LM",
            reference_model_name="wespeaker_voxceleb_resnet34",
            reference_model_version="LM",
        )
    )

    assert "Speaker Similarity" in html
    assert "descriptive cue" in html.lower()
    assert "<dt>Cosine similarity</dt><dd>0.842</dd>" in html
    assert "<code>my_target</code>" in html
    assert "wespeaker_voxceleb_resnet34@LM" in html
    # Ethical note reproduced inline, not just in tooltips.
    assert "not speaker verification" in html.lower()
    assert "not a judgement" in html.lower()


def test_html_speaker_similarity_shows_reference_model_on_mismatch():
    # An enrollment made under a different model version renders both
    # identifiers so a user can see what happened.
    html = _render(
        speaker_similarity=SpeakerSimilarityResult(
            cosine_similarity=0.5,
            reference_name="old_target",
            embedding_model_name="wespeaker_voxceleb_resnet34",
            embedding_model_version="LM",
            reference_model_name="wespeaker_voxceleb_resnet34",
            reference_model_version="v0.9",
        )
    )

    assert "<dt>Reference model</dt>" in html
    assert "wespeaker_voxceleb_resnet34@v0.9" in html


def test_html_omits_speaker_similarity_when_absent():
    html = _render()

    assert "Speaker Similarity" not in html


def test_html_legacy_pitch_expressiveness_fallback():
    html = _render(std_dev_semitones=None)

    assert "unavailable in this saved result" in html


# ── Visualization tests ─────────────────────────────────────────────────


def test_html_contains_gauge_svgs():
    html = _render()
    assert html.count('<div class="gauge-card">') >= 2


def test_html_contains_spectrum_bars():
    html = _render()
    assert "spectrum-row" in html
    assert "spectrum-bar-wrap" in html


# ── SVG helper unit tests ──────────────────────────────────────────────


def test_svg_spectrum_bar_contains_zones():
    svg = _svg_spectrum_bar(170.0, PITCH_RANGES)
    assert "<svg" in svg
    assert "rect" in svg
    assert "polygon" in svg  # diamond marker


def test_svg_spectrum_bar_boundary_values():
    svg_low = _svg_spectrum_bar(85.0, PITCH_RANGES)
    svg_high = _svg_spectrum_bar(255.0, PITCH_RANGES)
    assert "<svg" in svg_low
    assert "<svg" in svg_high


def test_svg_gauge_contains_arcs():
    svg = _svg_gauge(170.0, PITCH_RANGES, "Pitch", "Hz")
    assert "<svg" in svg
    assert "path" in svg
    assert "line" in svg  # needle


def test_svg_gauge_shows_classification():
    svg = _svg_gauge(200.0, PITCH_RANGES, "Pitch", "Hz")
    assert "Feminine" in svg


def test_html_contains_radar_chart():
    html = _render()
    assert "Voice Profile" in html
    assert "radar chart" in html.lower()


def test_html_contains_vowel_space_when_data_present():
    html = _render(include_vowel_data=True)
    assert "Vowel Space" in html
    assert "vowel space scatter" in html.lower()


def test_html_omits_vowel_space_without_data():
    html = _render(include_vowel_data=False)
    assert "Vowel Space" not in html


def test_html_contains_vowel_bars_when_data_present():
    html = _render(include_vowel_data=True)
    assert "Per-Vowel Resonance" in html


def test_html_omits_vowel_bars_without_data():
    html = _render(include_vowel_data=False)
    assert "Per-Vowel Resonance" not in html


def test_html_dl_tags_balance_when_per_vowel_missing():
    """Whole-recording-only reports must not emit a stray </dl>."""
    html = _render(include_per_vowel=False)

    assert html.count("<dl>") == html.count("</dl>")
    assert "Per-Vowel Formants" not in html


def test_html_dl_tags_balance_with_per_vowel_present():
    """Sanity check that the dual-mode shape also stays balanced."""
    html = _render(include_per_vowel=True)

    assert html.count("<dl>") == html.count("</dl>")
    assert "Per-Vowel Formants" in html


def test_html_contains_vowel_table_when_data_present():
    html = _render(include_vowel_data=True)
    assert "Vowel Class" in html
    assert "open (ah, aa)" in html
    assert "close-front (ee, ih)" in html


def test_svg_radar_produces_polygon():
    metrics = [
        ("Pitch", 170.0, PITCH_RANGES),
        ("Dispersion", 1133.3, FORMANT_DISPERSION_RANGES),
    ]
    svg = _svg_radar(metrics)
    assert "<svg" in svg
    assert "polygon" in svg


def test_svg_vowel_space_plots_segments():
    result = _make_result(include_vowel_data=True)
    svg = _svg_vowel_space(result)
    assert "<svg" in svg
    assert svg.count("<circle") >= 2


def test_svg_vowel_space_empty_without_segments():
    result = _make_result(include_vowel_data=False)
    svg = _svg_vowel_space(result)
    assert svg == ""


def test_svg_vowel_bars_renders_bars():
    result = _make_result(include_vowel_data=True)
    svg = _svg_vowel_bars(result)
    assert "<svg" in svg
    assert "rect" in svg


def test_svg_vowel_bars_empty_without_summaries():
    result = _make_result(include_vowel_data=False)
    svg = _svg_vowel_bars(result)
    assert svg == ""


# ── Path derivation ─────────────────────────────────────────────────────


def test_derive_html_path():
    assert _derive_html_path(Path("/foo/bar.wav")) == Path("/foo/bar_analysis.html")


def test_derive_html_path_preserves_directory():
    p = _derive_html_path(Path("/some/deep/dir/recording.wav"))
    assert p.parent == Path("/some/deep/dir")
    assert p.name == "recording_analysis.html"


# ── show_classification hidden (GitHub #309) ────────────────────────────


def test_html_hides_band_labels_when_classification_off() -> None:
    """Metrics built through a hidden-classification profile drop every
    gender-coding surface (gauges, spectrum, radar, legend) while values
    stay in the detailed sections."""
    from vocal_analyzer.models.profiles import get_profile, resolve_effective_profile

    result = _make_result()
    hidden_profile = resolve_effective_profile(
        get_profile(result.goal_profile), show_classification=False
    )
    metrics = build_metric_displays(result, goal_profile=hidden_profile)
    summary = generate_summary(result)

    html = render_html(result, summary, metrics=metrics)

    for band in ("Masculine", "Androgynous", "Reference bands"):
        assert band not in html
    # Metric values still render in the detailed sections.
    assert "170.0" in html


def test_html_shows_band_labels_when_classification_on() -> None:
    """The default profile renders the gender-coded gauges/spectrum."""
    html = _render()

    assert "Reference bands" in html
    assert "Masculine" in html
