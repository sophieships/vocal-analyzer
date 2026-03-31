"""Tests for the markdown renderer and path derivation."""

from pathlib import Path

from vocal_analyzer.cli.analyze_cmd import _derive_md_path
from vocal_analyzer.cli.display import render_markdown
from vocal_analyzer.models.results import (
    AnalysisResult,
    AudioInfo,
    FormantAggregate,
    FormantResult,
    HarmonicityResult,
    PerVowelFormantAnalysis,
    PitchResult,
    WholeRecordingFormantAnalysis,
)
from vocal_analyzer.summaries.interpreter import generate_summary, interpret_result


def _make_result(
    pitch_median: float = 170.0,
    f2_median: float = 1600.0,
    hnr: float = 22.0,
    std_dev: float = 30.0,
    label: str | None = None,
) -> AnalysisResult:
    return AnalysisResult(
        audio_info=AudioInfo(
            duration_seconds=5.0,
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
        ),
        formants=FormantResult(
            whole_recording=WholeRecordingFormantAnalysis(
                f1_median=500.0,
                f2_median=f2_median,
                f3_median=2800.0,
                num_voiced_frames=100,
            ),
            per_vowel=PerVowelFormantAnalysis(
                aggregate=FormantAggregate(
                    f1_median=515.0,
                    f2_median=f2_median + 75.0,
                    f3_median=2825.0,
                ),
            ),
        ),
        harmonicity=HarmonicityResult(mean_hnr_db=hnr),
        timestamp="2026-03-30T12:00:00+00:00",
    )


def _render(**kwargs) -> str:
    """Helper: build result, interpret, summarize, render markdown."""
    label = kwargs.pop("label", None)
    result = _make_result(**kwargs)
    insights = interpret_result(result)
    summary = generate_summary(result, insights)
    return render_markdown(result, insights, summary, label=label)


def test_render_markdown_contains_header():
    md = _render()
    assert "# Voice Analysis" in md
    assert "2026.03.30" in md


def test_render_markdown_with_label():
    md = _render(label="week 3 practice")
    assert "week 3 practice" in md


def test_render_markdown_without_label():
    md = _render()
    # Header should end with the date, no trailing label text
    header_line = md.split("\n")[0]
    assert header_line == "# Voice Analysis — 2026.03.30"


def test_render_markdown_metadata():
    md = _render()
    assert "`/tmp/test.wav`" in md
    assert "44100 Hz" in md
    assert "5.0s" in md
    assert "85%" in md


def test_render_markdown_metrics_table():
    md = _render()
    assert "| Metric | Value | Classification |" in md
    assert "170.0 Hz" in md  # pitch median
    assert "1600.0 Hz" in md  # F2 median


def test_render_markdown_detailed_results():
    md = _render()
    assert "## Detailed Results" in md
    assert "### Pitch (F0)" in md
    assert "**Mean:** 170.0 Hz" in md
    assert "**Median:** 170.0 Hz" in md
    assert "### Whole-Recording Formants" in md
    assert "### Per-Vowel Formants" in md
    assert "**F2 median:** 1600.0 Hz" in md
    assert "### Voice Quality" in md
    assert "**HNR:** 22.0 dB" in md


def test_render_markdown_insights():
    md = _render()
    assert "## Insights & Suggestions" in md
    # Insights with suggestions should have ### headings and blockquotes
    assert "### " in md.split("## Insights")[1]
    assert "> " in md.split("## Insights")[1]


def test_render_markdown_summary():
    md = _render()
    assert "## Summary" in md
    # Summary text should follow the heading
    summary_section = md.split("## Summary")[1]
    assert len(summary_section.strip()) > 0


def test_derive_md_path():
    assert _derive_md_path(Path("/foo/bar.wav")) == Path("/foo/bar_analysis.md")


def test_derive_md_path_preserves_directory():
    p = _derive_md_path(Path("/some/deep/dir/recording.wav"))
    assert p.parent == Path("/some/deep/dir")
    assert p.name == "recording_analysis.md"
