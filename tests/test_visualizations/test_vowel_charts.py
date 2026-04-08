"""Tests for the shared vowel-space and vowel-bars SVG builders."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    PerVowelFormantAnalysis,
    PitchResult,
    VowelClassSummary,
    VowelSegment,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.visualizations.vowel_charts import (
    VOWEL_DOT_COLORS,
    render_vowel_bars_svg,
    render_vowel_space_svg,
)


def _make_result(
    *,
    include_vowel_data: bool = True,
) -> AnalysisResult:
    segments: list[VowelSegment] = []
    summaries: list[VowelClassSummary] = []
    if include_vowel_data:
        segments = [
            VowelSegment(
                start_time=0.1, end_time=0.2, duration=0.1,
                f1=515.0, f2=1675.0, f3=2825.0,
                stability_score=0.9, vowel_class="open",
            ),
            VowelSegment(
                start_time=0.3, end_time=0.4, duration=0.1,
                f1=330.0, f2=2100.0, f3=2800.0,
                stability_score=0.0, vowel_class="close-front",
            ),
        ]
        summaries = [
            VowelClassSummary(
                vowel_class="open", count=1,
                f1_median=515.0, f2_median=1675.0, f3_median=2825.0,
                f1_std=0.0, f2_std=0.0,
            ),
            VowelClassSummary(
                vowel_class="close-front", count=1,
                f1_median=330.0, f2_median=2100.0, f3_median=2800.0,
                f1_std=0.0, f2_std=0.0,
            ),
        ]

    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
            sample_rate=44100,
            num_channels=1,
            file_path="/tmp/test.wav",
        ),
        pitch=PitchResult(
            mean=170.0, median=170.0, min=140.0, max=200.0,
            std_dev=30.0, range=60.0, percentage_voiced=0.85,
            std_dev_semitones=3.2,
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0, f2_median=1600.0, f3_median=2800.0,
                num_voiced_frames=100, f4_median=3900.0,
                formant_dispersion_hz=1133.3, vtl_cm=15.44,
            ),
            per_vowel=(
                PerVowelFormantAnalysis(
                    aggregate=FormantAggregate(
                        f1_median=515.0, f2_median=1675.0, f3_median=2825.0,
                    ),
                    vowel_segments=segments,
                    vowel_summaries=summaries,
                )
                if include_vowel_data
                else None
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=22.0),
    )


def test_render_vowel_space_svg_returns_empty_when_no_segments():
    result = _make_result(include_vowel_data=False)
    assert render_vowel_space_svg(result) == ""


def test_render_vowel_bars_svg_returns_empty_when_no_summaries():
    result = _make_result(include_vowel_data=False)
    assert render_vowel_bars_svg(result) == ""


def test_render_vowel_space_svg_emits_one_dot_per_segment():
    result = _make_result()
    svg = render_vowel_space_svg(result)
    assert svg.startswith("<svg")
    assert svg.endswith("</svg>")
    # Two segments → at least two data circles. Reference markers add more
    # circles, so we just lower-bound by counting.
    dot_count = svg.count('opacity="0.65"')
    assert dot_count == 2


def test_render_vowel_space_svg_uses_vowel_class_colors():
    result = _make_result()
    svg = render_vowel_space_svg(result)
    # Both classes that appear in the segments should be colored.
    assert VOWEL_DOT_COLORS["open"] in svg
    assert VOWEL_DOT_COLORS["close-front"] in svg


def test_render_vowel_space_svg_dot_radius_scales_with_stability():
    result = _make_result()
    svg = render_vowel_space_svg(result)
    # Stability 0.9 → 2.5 + 0.9*2.5 = 4.75 ; stability 0.0 → 2.5
    assert 'r="4.8"' in svg or 'r="4.7"' in svg
    assert 'r="2.5"' in svg


def test_render_vowel_bars_svg_emits_one_bar_per_summary():
    result = _make_result()
    svg = render_vowel_bars_svg(result)
    assert svg.startswith("<svg")
    assert svg.endswith("</svg>")
    # One <rect> per vowel class summary.
    assert svg.count("<rect") == 2


def test_render_vowel_bars_svg_uses_vowel_class_colors():
    result = _make_result()
    svg = render_vowel_bars_svg(result)
    assert VOWEL_DOT_COLORS["open"] in svg
    assert VOWEL_DOT_COLORS["close-front"] in svg


def test_render_vowel_bars_svg_includes_f2_value_label():
    result = _make_result()
    svg = render_vowel_bars_svg(result)
    # F2 medians for both summaries appear as numeric labels above each bar.
    assert ">1675<" in svg
    assert ">2100<" in svg


def test_render_vowel_space_svg_size_argument_drives_viewbox():
    result = _make_result()
    svg = render_vowel_space_svg(result, size=320)
    assert 'viewBox="0 0 320 320"' in svg


def test_render_vowel_bars_svg_dimensions_drive_viewbox():
    result = _make_result()
    svg = render_vowel_bars_svg(result, width=600, height=300)
    assert 'viewBox="0 0 600 300"' in svg


def test_vowel_chart_svgs_parse_as_strict_xml():
    """Both SVG builders must produce strict XML.

    The dashboard injects these strings via ``DOMParser('image/svg+xml')``,
    which is strict XML and only knows the five built-in entities. Using
    HTML-only named entities like ``&emsp;`` (or any other unparseable
    construct) makes the parser bail out and the chart silently degrades to
    the textual error fallback. Parsing both outputs with ``xml.etree``
    locks in the rule that nothing in the SVG depends on HTML semantics.
    """
    result = _make_result()
    space_svg = render_vowel_space_svg(result)
    bars_svg = render_vowel_bars_svg(result)
    # ET.fromstring raises ParseError on any non-XML construct, including
    # the &emsp; HTML-only entity that previously broke the dashboard.
    ET.fromstring(space_svg)
    ET.fromstring(bars_svg)
