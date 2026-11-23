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
from vocal_analyzer.visualizations import vowel_charts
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
                start_time=0.1,
                end_time=0.2,
                duration=0.1,
                f1=515.0,
                f2=1675.0,
                f3=2825.0,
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
                stability_score=0.0,
                vowel_class="close-front",
            ),
        ]
        summaries = [
            VowelClassSummary(
                vowel_class="open",
                count=1,
                f1_median=515.0,
                f2_median=1675.0,
                f3_median=2825.0,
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
            per_vowel=(
                PerVowelFormantAnalysis(
                    aggregate=FormantAggregate(
                        f1_median=515.0,
                        f2_median=1675.0,
                        f3_median=2825.0,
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
    dots = ET.fromstring(svg).findall('.//{http://www.w3.org/2000/svg}circle[@opacity="0.65"]')
    assert len(dots) == 2
    assert [dot.attrib["fill"] for dot in dots] == [
        VOWEL_DOT_COLORS["open"],
        VOWEL_DOT_COLORS["close-front"],
    ]
    assert float(dots[0].attrib["r"]) > float(dots[1].attrib["r"]) > 0


def test_render_vowel_bars_svg_includes_f2_value_label():
    result = _make_result()
    svg = render_vowel_bars_svg(result)
    # F2 medians for both summaries appear as numeric labels above each bar.
    assert ">1675<" in svg
    assert ">2100<" in svg


def test_vowel_chart_svgs_parse_as_strict_xml_with_svg_namespace():
    """Both SVG builders must produce strict XML in the SVG namespace.

    The dashboard injects these strings via ``DOMParser('image/svg+xml')``,
    which is strict XML and only knows the five built-in entities. Two
    things had to be true for the dashboard to actually render the chart
    instead of silently falling back to the textual error rendering:

    1. No HTML-only constructs (e.g. the ``&emsp;`` named entity, which
       isn't defined in the XML core entity set).
    2. The root ``<svg>`` element carries an explicit
       ``xmlns="http://www.w3.org/2000/svg"`` declaration. Without it the
       parsed nodes have no namespace, and once they're imported into the
       host HTML document the browser treats them as unknown HTML
       elements rather than SVG — the chart "renders" as a 17000-pixel
       wall of text content with no graphics.

    Parsing both outputs with ``xml.etree`` locks in both rules: it
    raises on bad entities and exposes the namespace via ``Element.tag``.
    """
    result = _make_result()
    space_svg = render_vowel_space_svg(result)
    bars_svg = render_vowel_bars_svg(result)

    space_root = ET.fromstring(space_svg)
    bars_root = ET.fromstring(bars_svg)

    # ET represents namespaced tags as ``{namespace}localname``.
    expected_tag = "{http://www.w3.org/2000/svg}svg"
    assert space_root.tag == expected_tag
    assert bars_root.tag == expected_tag


_SVG_TEXT = "{http://www.w3.org/2000/svg}text"


def _svg_texts(svg: str) -> list[str]:
    return [element.text or "" for element in ET.fromstring(svg).iter(_SVG_TEXT)]


def test_vowel_space_svg_labels_every_vowel_class_center():
    texts = _svg_texts(render_vowel_space_svg(_make_result()))

    for label in ("close-front", "mid-front", "open", "mid-back", "close-back", "mid-central"):
        assert label in texts


def test_vowel_bars_svg_labels_each_summarized_vowel_class():
    texts = _svg_texts(render_vowel_bars_svg(_make_result()))

    assert "open" in texts
    assert "close-front" in texts


def test_vowel_space_svg_escapes_markup_in_a_class_label(monkeypatch):
    monkeypatch.setattr(
        vowel_charts,
        "VOWEL_CLASSES",
        {"open": {"f1_center": 720, "f2_center": 1250, "label": "a<b & \"c\" (x)"}},
    )

    svg = render_vowel_space_svg(_make_result())

    assert "a&lt;b &amp; &quot;c&quot;</text>" in svg
    assert 'a<b & "c"' in _svg_texts(svg)


def test_vowel_bars_svg_escapes_markup_in_a_class_label(monkeypatch):
    monkeypatch.setattr(vowel_charts, "vowel_class_label", lambda _vowel_class: "a<b & 'c'")

    svg = render_vowel_bars_svg(_make_result())

    assert "a&lt;b &amp; &#x27;c&#x27;</text>" in svg
    assert _svg_texts(svg).count("a<b & 'c'") == 2
