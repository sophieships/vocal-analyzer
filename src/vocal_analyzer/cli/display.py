"""Rich terminal display for analysis results."""

from __future__ import annotations

import json

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from vocal_analyzer.models.ranges import (
    ALL_RANGES,
    F1_RANGES,
    F2_RANGES,
    F3_RANGES,
    HNR_RANGES,
    PITCH_RANGES,
    PITCH_VARIABILITY_RANGES,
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
    fem_width = (ranges.feminine.high - ranges.feminine.low) / full_span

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
        for i in range(width):
            if char_index == marker_pos:
                bar.append("◆", style=f"bold white on {color}")
            else:
                bar.append("━", style=color)
            char_index += 1

    return bar


def _format_classification(classification: str) -> Text:
    """Format a classification label with color."""
    color = COLORS.get(classification, "white")
    return Text(classification.capitalize(), style=f"bold {color}")


def render_analysis(result: AnalysisResult, insights: list[Insight], summary: str) -> None:
    """Render the full analysis to the terminal."""
    console.print()

    # Header
    console.print(
        Panel(
            f"[bold]Voice Analysis Results[/bold]\n"
            f"File: {result.audio_info.file_path}\n"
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

    comparisons = [
        ("Pitch (F0 median)", result_a.pitch.median, result_b.pitch.median, "Hz", PITCH_RANGES),
        ("Pitch Std Dev", result_a.pitch.std_dev, result_b.pitch.std_dev, "Hz", PITCH_VARIABILITY_RANGES),
        ("F1 median", result_a.formants.f1_median, result_b.formants.f1_median, "Hz", F1_RANGES),
        ("F2 median", result_a.formants.f2_median, result_b.formants.f2_median, "Hz", F2_RANGES),
        ("F3 median", result_a.formants.f3_median, result_b.formants.f3_median, "Hz", F3_RANGES),
        ("HNR", result_a.harmonicity.mean_hnr_db, result_b.harmonicity.mean_hnr_db, "dB", HNR_RANGES),
    ]

    for name, val_a, val_b, unit, ranges in comparisons:
        delta = val_b - val_a
        # For all our metrics, higher = more feminine
        if delta > 0:
            arrow = f"[green]▲ +{delta:.1f} {unit}[/green]"
        elif delta < 0:
            arrow = f"[red]▼ {delta:.1f} {unit}[/red]"
        else:
            arrow = f"[dim]— 0.0 {unit}[/dim]"

        class_a = _format_classification(ranges.classify(val_a))
        class_b = _format_classification(ranges.classify(val_b))

        table.add_row(
            name,
            f"{val_a:.1f} {unit}",
            f"{val_b:.1f} {unit}",
            arrow,
        )

    console.print(table)
    console.print()


def render_history(sessions: list[dict]) -> None:
    """Render a history table of past sessions.

    Expects a list of dicts with keys: date, label, pitch_median, f2_median, hnr, classification.
    """
    console.print()
    console.print("[bold]Session History[/bold]")
    console.print()

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("#", width=4, justify="right")
    table.add_column("Date", width=12)
    table.add_column("Label", width=20)
    table.add_column("Pitch (F0)", width=12, justify="right")
    table.add_column("Resonance (F2)", width=14, justify="right")
    table.add_column("HNR", width=10, justify="right")

    for i, session in enumerate(sessions, 1):
        pitch_class = PITCH_RANGES.classify(session["pitch_median"])
        f2_class = F2_RANGES.classify(session["f2_median"])
        hnr_class = HNR_RANGES.classify(session["hnr"])

        table.add_row(
            str(i),
            session["date"],
            session.get("label", "—"),
            Text(f"{session['pitch_median']:.0f} Hz", style=COLORS[pitch_class]),
            Text(f"{session['f2_median']:.0f} Hz", style=COLORS[f2_class]),
            Text(f"{session['hnr']:.1f} dB", style=COLORS[hnr_class]),
        )

    console.print(table)
    console.print()
