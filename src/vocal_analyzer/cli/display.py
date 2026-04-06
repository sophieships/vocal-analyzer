"""Rich terminal display for analysis results."""

from __future__ import annotations

import json
from datetime import datetime
from typing import NotRequired, TypedDict

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ
from vocal_analyzer.engine.vowel_segments import VOWEL_CLASSES
from vocal_analyzer.models.ranges import (
    ALL_RANGES,
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.interpreter import Insight

console = Console()

# Colors for each classification
COLORS = {
    "masculine": "blue",
    "androgynous": "yellow",
    "feminine": "magenta",
}

BAR_WIDTH = 40


class HistoryRow(TypedDict):
    """CLI history row with optional descriptive-only metrics."""

    date: str
    label: str
    pitch_median: float
    hnr: float
    formant_dispersion_hz: NotRequired[float | None]
    spectral_tilt: NotRequired[float | None]


def _format_optional_hz(value: float | None, *, precision: int = 1) -> str:
    """Format a possibly-missing formant value for terminal or markdown output."""
    return f"{value:.{precision}f} Hz" if value is not None else "unavailable"


def _voice_quality_metric_label(result: AnalysisResult) -> str:
    vq = result.voice_quality
    if vq is None:
        return "Spectral tilt (H1-H2)"
    if vq.preferred_metric == "h1_a3":
        return "H1*-A3*"
    if vq.preferred_metric == "corrected_h1_h2":
        return "corrected H1*-H2*"
    if vq.preferred_metric == "raw_h1_h2":
        return "raw H1-H2"
    if vq.h1_a3_db is not None:
        return "H1*-A3*"
    if vq.corrected_h1_h2_db is not None:
        return "corrected H1*-H2*"
    return "raw H1-H2"


def _voice_quality_render_parts(result: AnalysisResult) -> tuple[str, str, str | None]:
    vq = result.voice_quality
    if vq is None:
        if result.spectral_tilt is not None:
            return ("Spectral tilt (H1-H2)", f"{result.spectral_tilt:.1f} dB", None)
        return ("Voice quality", "unavailable in this saved result", None)

    if vq.raw_h1_h2_suppressed_at_high_f0:
        raw_note = (
            f"Raw H1-H2 retained at {vq.raw_h1_h2_db:.1f} dB for compatibility."
            if vq.raw_h1_h2_db is not None
            else "Raw H1-H2 retained for compatibility."
        )
        return (
            "Voice quality",
            f"no preferred metric above {HIGH_F0_SUPPRESSION_HZ:.0f} Hz",
            raw_note,
        )

    value = vq.preferred_value()
    if value is not None:
        return (_voice_quality_metric_label(result), f"{value:.1f} dB", None)

    if result.spectral_tilt is not None:
        return ("Spectral tilt (H1-H2)", f"{result.spectral_tilt:.1f} dB", None)
    return ("Voice quality", "unavailable in this saved result", None)


def _render_range_bar(value: float, ranges: MetricRanges) -> Text:
    """Render a colored bar showing where a value falls on the spectrum."""
    full_low = ranges.masculine.low
    full_high = ranges.feminine.high
    full_span = full_high - full_low

    if full_span == 0:
        return Text("N/A")

    # Calculate segment widths proportional to their range
    masc_width = (ranges.masculine.high - ranges.masculine.low) / full_span
    andro_width = (ranges.androgynous.high - ranges.androgynous.low) / full_span

    masc_chars = max(1, round(masc_width * BAR_WIDTH))
    andro_chars = max(1, round(andro_width * BAR_WIDTH))
    fem_chars = BAR_WIDTH - masc_chars - andro_chars

    # Build the bar
    bar = Text()
    segments = [
        ("masculine", masc_chars),
        ("androgynous", andro_chars),
        ("feminine", fem_chars),
    ]

    # Calculate marker position
    position = ranges.position(value)
    marker_pos = round(position * (BAR_WIDTH - 1))
    marker_pos = max(0, min(BAR_WIDTH - 1, marker_pos))

    char_index = 0
    for label, width in segments:
        color = COLORS[label]
        for _i in range(width):
            if char_index == marker_pos:
                bar.append("◆", style=f"bold white on {color}")
            else:
                bar.append("━", style=color)
            char_index += 1

    return bar


def _format_classification(classification: str) -> Text:
    """Format a classification label with color."""
    if not classification:
        return Text("—", style="dim")
    color = COLORS.get(classification, "white")
    return Text(classification.capitalize(), style=f"bold {color}")


def render_analysis(result: AnalysisResult, insights: list[Insight], summary: str) -> None:
    """Render the full analysis to the terminal."""
    console.print()

    # Header
    if result.audio_info.recording_date:
        rec_dt = datetime.fromisoformat(result.audio_info.recording_date)
        recorded_line = f"Recorded: {rec_dt.strftime('%Y-%m-%d')} | "
    else:
        recorded_line = ""
    analysis_dt = datetime.fromisoformat(result.timestamp)
    console.print(
        Panel(
            f"[bold]Voice Analysis Results[/bold]\n"
            f"File: {result.audio_info.file_path}\n"
            f"{recorded_line}Analyzed: {analysis_dt.strftime('%Y-%m-%d')}\n"
            f"Duration: {result.audio_info.duration_seconds:.1f}s | "
            f"Sample rate: {result.audio_info.sample_rate} Hz | "
            f"Voiced: {result.pitch.percentage_voiced:.0%}",
            border_style="bright_cyan",
        )
    )

    # Metrics table with range bars
    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Metric", width=28)
    table.add_column("Value", width=10, justify="right")
    table.add_column("Range", width=14, justify="center")
    table.add_column("Spectrum", width=BAR_WIDTH + 2)

    # Map insights to their ranges
    metric_range_map: list[tuple[Insight, MetricRanges]] = []
    for insight in insights:
        if not insight.classification:
            continue
        for r in ALL_RANGES:
            if r.metric_name == insight.metric_name:
                metric_range_map.append((insight, r))
                break

    for insight, ranges in metric_range_map:
        bar = _render_range_bar(insight.value, ranges)
        classification = _format_classification(insight.classification)
        table.add_row(
            insight.metric_name,
            f"{insight.value:.1f} {insight.unit}",
            classification,
            bar,
        )

    console.print(table)

    # Range legend
    legend = Text()
    legend.append("  ━━ ", style="blue")
    legend.append("Masculine  ", style="dim")
    legend.append("━━ ", style="yellow")
    legend.append("Androgynous  ", style="dim")
    legend.append("━━ ", style="magenta")
    legend.append("Feminine  ", style="dim")
    legend.append("◆ ", style="bold white")
    legend.append("= You", style="dim")
    console.print(legend)
    console.print()

    if result.pitch.std_dev_semitones is not None:
        console.print(
            "[bold]Pitch Expressiveness[/bold] "
            f"{result.pitch.std_dev_semitones:.1f} ST (semitone SD around your median pitch)"
        )
        console.print()

    if result.formants.whole_recording is not None:
        console.print("[bold]Whole-Recording Resonance[/bold]")
        dispersion = result.formants.whole_recording.formant_dispersion_hz
        vtl_cm = result.formants.whole_recording.vtl_cm
        console.print(
            f"  F1 {result.formants.whole_recording.f1_median:.1f} Hz"
            f" | F2 {result.formants.whole_recording.f2_median:.1f} Hz"
            f" | F3 {result.formants.whole_recording.f3_median:.1f} Hz"
            f" | Dispersion {_format_optional_hz(dispersion)}"
            f" | VTL {f'{vtl_cm:.2f} cm' if vtl_cm is not None else 'unavailable'}"
            f" | {result.formants.whole_recording.num_voiced_frames} voiced frames"
        )
    console.print()

    console.print("[bold]Voice Quality[/bold]")
    (
        voice_quality_label,
        voice_quality_value,
        voice_quality_note,
    ) = _voice_quality_render_parts(result)
    console.print(
        f"  {voice_quality_label} {voice_quality_value}"
        f" | HNR {result.harmonicity.mean_hnr_db:.1f} dB"
    )
    if voice_quality_note is not None:
        console.print(f"  [dim]{voice_quality_note}[/dim]")
    console.print()

    # Per-vowel breakdown (if segments were detected)
    if result.formants.per_vowel is not None:
        aggregate = result.formants.per_vowel.aggregate
        console.print("[bold]Per-Vowel Resonance[/bold]")
        console.print(
            f"  Aggregate F1 {aggregate.f1_median:.1f} Hz"
            f" | F2 {aggregate.f2_median:.1f} Hz"
            f" | F3 {_format_optional_hz(aggregate.f3_median)}"
        )
        console.print()

        console.print("[bold]Per-Vowel Resonance Breakdown[/bold]")
        console.print()

        vowel_table = Table(show_header=True, header_style="bold", expand=True)
        vowel_table.add_column("Vowel Class", width=26)
        vowel_table.add_column("Count", width=7, justify="right")
        vowel_table.add_column("F1", width=10, justify="right")
        vowel_table.add_column("F2", width=10, justify="right")
        vowel_table.add_column("F3", width=10, justify="right")

        for vs in result.formants.vowel_summaries:
            vowel_label = VOWEL_CLASSES.get(vs.vowel_class, {}).get("label", vs.vowel_class)

            vowel_table.add_row(
                vowel_label,
                str(vs.count),
                f"{vs.f1_median:.0f} Hz",
                f"{vs.f2_median:.0f} Hz",
                _format_optional_hz(vs.f3_median, precision=0),
            )

        console.print(vowel_table)

        n_segs = len(result.formants.vowel_segments)
        console.print(
            f"  [dim]{n_segs} vowel segment{'s' if n_segs != 1 else ''} detected, "
            "formants weighted by stability and duration[/dim]",
        )
        console.print()

    # Insights with suggestions
    suggestion_insights = [i for i in insights if i.suggestion]
    if suggestion_insights:
        console.print("[bold]Insights & Suggestions[/bold]")
        console.print()
        for insight in suggestion_insights:
            console.print(f"  [bold]{insight.metric_name}[/bold]")
            console.print(f"  {insight.explanation}")
            if insight.suggestion:
                console.print(f"  → {insight.suggestion}")
            console.print()

    # Summary
    console.print(Panel(summary, title="Summary", border_style="green"))


def render_json(result: AnalysisResult) -> None:
    """Render analysis result as JSON to stdout."""
    console.print_json(json.dumps(result.to_dict(), indent=2))


def render_comparison(
    label_a: str,
    result_a: AnalysisResult,
    label_b: str,
    result_b: AnalysisResult,
) -> None:
    """Render a side-by-side comparison of two analysis results."""
    def _format_change(delta: float, unit: str) -> str:
        if delta > 0:
            return f"[dim]▲ +{delta:.1f} {unit}[/dim]"
        if delta < 0:
            return f"[dim]▼ {delta:.1f} {unit}[/dim]"
        return f"[dim]- 0.0 {unit}[/dim]"

    def _comparison_formants(
        result: AnalysisResult,
    ) -> tuple[float | None, float | None, float | None]:
        if result.formants.whole_recording is not None:
            return (
                result.formants.whole_recording.f1_median,
                result.formants.whole_recording.f2_median,
                result.formants.whole_recording.f3_median,
            )
        if result.formants.per_vowel is not None:
            aggregate = result.formants.per_vowel.aggregate
            return aggregate.f1_median, aggregate.f2_median, aggregate.f3_median
        return None, None, None

    console.print()
    console.print(Panel(
        f"[bold]Comparing[/bold]: {label_a} vs {label_b}",
        border_style="bright_cyan",
    ))

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Metric", width=28)
    table.add_column(label_a, width=14, justify="right")
    table.add_column(label_b, width=14, justify="right")
    table.add_column("Change", width=14, justify="right")

    a, b = result_a, result_b
    a_f1, a_f2, a_f3 = _comparison_formants(a)
    b_f1, b_f2, b_f3 = _comparison_formants(b)
    comparisons = [
        ("Pitch (F0 median)", a.pitch.median, b.pitch.median, "Hz", True),
        (
            "Pitch Expressiveness",
            a.pitch.std_dev_semitones,
            b.pitch.std_dev_semitones,
            "ST",
            None,
        ),
        (
            "Formant Dispersion",
            a.formants.formant_dispersion_hz,
            b.formants.formant_dispersion_hz,
            "Hz",
            True,
        ),
        (
            "Spectral Tilt (H1-H2)",
            a.spectral_tilt,
            b.spectral_tilt,
            "dB",
            True,
        ),
        ("Estimated VTL", a.formants.vtl_cm, b.formants.vtl_cm, "cm", None),
        ("F1 median", a_f1, b_f1, "Hz", None),
        ("F2 median", a_f2, b_f2, "Hz", None),
        ("F3 median", a_f3, b_f3, "Hz", None),
        ("HNR", a.harmonicity.mean_hnr_db, b.harmonicity.mean_hnr_db, "dB", None),
    ]

    for name, val_a, val_b, unit, higher_is_more_feminine in comparisons:
        if val_a is None or val_b is None:
            display_a = "—"
            display_b = "—"
            if val_a is not None:
                display_a = f"{val_a:.1f} {unit}"
            if val_b is not None:
                display_b = f"{val_b:.1f} {unit}"
            if name == "F3 median":
                if val_a is None:
                    display_a = "unavailable"
                if val_b is None:
                    display_b = "unavailable"
            arrow = "[dim]N/A[/dim]"
        else:
            delta = val_b - val_a
            display_a = f"{val_a:.1f} {unit}"
            display_b = f"{val_b:.1f} {unit}"
            if higher_is_more_feminine is None:
                arrow = _format_change(delta, unit)
            else:
                is_progress = (
                    delta > 0 if higher_is_more_feminine else delta < 0
                )
                if is_progress:
                    if delta > 0:
                        arrow = f"[green]▲ +{delta:.1f} {unit}[/green]"
                    else:
                        arrow = f"[green]▼ {delta:.1f} {unit}[/green]"
                elif delta != 0:
                    if delta > 0:
                        arrow = f"[red]▲ +{delta:.1f} {unit}[/red]"
                    else:
                        arrow = f"[red]▼ {delta:.1f} {unit}[/red]"
                else:
                    arrow = f"[dim]- 0.0 {unit}[/dim]"

        table.add_row(
            name,
            display_a,
            display_b,
            arrow,
        )

    console.print(table)
    console.print()


def render_history(sessions: list[HistoryRow]) -> None:
    """Render a history table of past sessions.

    Required keys: date, label, pitch_median, hnr.
    Optional descriptive-only keys: formant_dispersion_hz, spectral_tilt.
    """
    console.print()
    console.print("[bold]Session History[/bold]")
    console.print()

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("#", width=4, justify="right")
    table.add_column("Date", width=12)
    table.add_column("Label", width=20)
    table.add_column("Pitch (F0)", width=12, justify="right")
    table.add_column("Dispersion", width=14, justify="right")
    table.add_column("Tilt", width=10, justify="right")
    table.add_column("HNR", width=10, justify="right")

    for i, session in enumerate(sessions, 1):
        pitch_class = PITCH_RANGES.classify(session["pitch_median"])
        dispersion = session.get("formant_dispersion_hz")
        spectral_tilt = session.get("spectral_tilt")
        dispersion_text = Text("unavailable", style="dim")
        spectral_tilt_text = Text("unavailable", style="dim")
        if dispersion is not None:
            dispersion_class = FORMANT_DISPERSION_RANGES.classify(dispersion)
            dispersion_text = Text(f"{dispersion:.0f} Hz", style=COLORS[dispersion_class])
        if spectral_tilt is not None:
            spectral_tilt_text = Text(f"{spectral_tilt:.1f} dB")

        table.add_row(
            str(i),
            session["date"],
            session.get("label", "—"),
            Text(f"{session['pitch_median']:.0f} Hz", style=COLORS[pitch_class]),
            dispersion_text,
            spectral_tilt_text,
            Text(f"{session['hnr']:.1f} dB"),
        )

    console.print(table)
    console.print()


def render_markdown(
    result: AnalysisResult,
    insights: list[Insight],
    summary: str,
    label: str | None = None,
) -> str:
    """Render the full analysis as a markdown document.

    Returns the markdown string; the caller is responsible for writing it to disk.
    """
    analysis_dt = datetime.fromisoformat(result.timestamp)

    if result.audio_info.recording_date:
        recording_dt = datetime.fromisoformat(result.audio_info.recording_date)
        title_date = recording_dt.strftime("%Y.%m.%d")
        recorded_str = recording_dt.strftime("%Y-%m-%d")
    else:
        title_date = analysis_dt.strftime("%Y.%m.%d")
        recorded_str = "unknown"

    title = f"# Voice Analysis — {title_date}"
    if label:
        title += f" {label}"

    lines: list[str] = [
        title,
        "",
        f"**File:** `{result.audio_info.file_path}`  ",
        f"**Recorded:** {recorded_str}  ",
        f"**Analyzed:** {analysis_dt.strftime('%Y-%m-%d')}  ",
        f"**Duration:** {result.audio_info.duration_seconds:.1f}s | "
        f"**Sample rate:** {result.audio_info.sample_rate} Hz | "
        f"**Voiced:** {result.pitch.percentage_voiced:.0%}",
        "",
        "---",
        "",
        "## Metrics",
        "",
        "| Metric | Value | Classification |",
        "|--------|------:|:--------------:|",
    ]

    for insight in insights:
        # The summary table is intentionally limited to classified metrics.
        # Descriptive-only insights like Pitch Expressiveness live below.
        if insight.classification:
            lines.append(
                f"| {insight.metric_name} "
                f"| {insight.value:.1f} {insight.unit} "
                f"| {insight.classification.capitalize()} |"
            )

    lines += [
        "",
        "## Detailed Results",
        "",
        "### Pitch (F0)",
        f"- **Mean:** {result.pitch.mean:.1f} Hz",
        f"- **Median:** {result.pitch.median:.1f} Hz",
        f"- **Range:** {result.pitch.min:.1f} - {result.pitch.max:.1f} Hz",
        (
            f"- **Pitch expressiveness:** {result.pitch.std_dev_semitones:.1f} ST"
            if result.pitch.std_dev_semitones is not None
            else "- **Pitch expressiveness:** unavailable in this saved result"
        ),
        "",
    ]

    if result.formants.whole_recording is not None:
        lines += [
            "",
            "### Whole-Recording Formants",
            f"- **F1 median:** {result.formants.whole_recording.f1_median:.1f} Hz",
            f"- **F2 median:** {result.formants.whole_recording.f2_median:.1f} Hz",
            f"- **F3 median:** {result.formants.whole_recording.f3_median:.1f} Hz",
            (
                "- **Formant dispersion:** "
                f"{result.formants.whole_recording.formant_dispersion_hz:.1f} Hz"
                if result.formants.whole_recording.formant_dispersion_hz is not None
                else "- **Formant dispersion:** unavailable"
            ),
            (
                f"- **Estimated VTL:** {result.formants.whole_recording.vtl_cm:.2f} cm"
                if result.formants.whole_recording.vtl_cm is not None
                else "- **Estimated VTL:** unavailable"
            ),
            f"- **Voiced frames:** {result.formants.whole_recording.num_voiced_frames}",
        ]

    if result.formants.per_vowel is not None:
        aggregate = result.formants.per_vowel.aggregate
        lines += [
            "",
            "### Per-Vowel Formants",
            f"- **Aggregate F1:** {aggregate.f1_median:.1f} Hz",
            f"- **Aggregate F2:** {aggregate.f2_median:.1f} Hz",
            f"- **Aggregate F3:** {_format_optional_hz(aggregate.f3_median)}",
            "",
            "### Per-Vowel Resonance Breakdown",
            "",
            "| Vowel Class | Count | F1 | F2 | F3 |",
            "|-------------|------:|---:|---:|---:|",
        ]
        for vs in result.formants.vowel_summaries:
            vowel_label = VOWEL_CLASSES.get(vs.vowel_class, {}).get("label", vs.vowel_class)
            f3_str = _format_optional_hz(vs.f3_median, precision=0)
            lines.append(
                f"| {vowel_label} | {vs.count} "
                f"| {vs.f1_median:.0f} Hz | {vs.f2_median:.0f} Hz "
                f"| {f3_str} |"
            )
        n_segs = len(result.formants.vowel_segments)
        lines.append("")
        lines.append(
            f"*{n_segs} vowel segment{'s' if n_segs != 1 else ''} detected, "
            "formants weighted by stability and duration.*"
        )

    lines += [
        "",
        "### Voice Quality",
    ]
    (
        voice_quality_label,
        voice_quality_value,
        voice_quality_note,
    ) = _voice_quality_render_parts(result)
    lines += [
        f"- **{voice_quality_label}:** {voice_quality_value}",
        *(
            [f"- **Voice-quality note:** {voice_quality_note}"]
            if voice_quality_note is not None
            else []
        ),
        f"- **HNR:** {result.harmonicity.mean_hnr_db:.1f} dB",
        "",
        "## Insights & Suggestions",
        "",
    ]

    suggestion_insights = [i for i in insights if i.suggestion]
    for insight in suggestion_insights:
        lines.append(f"### {insight.metric_name}")
        lines.append(insight.explanation)
        lines.append("")
        lines.append(f"> {insight.suggestion}")
        lines.append("")

    lines += [
        "## Summary",
        "",
        summary,
        "",
    ]

    return "\n".join(lines)
