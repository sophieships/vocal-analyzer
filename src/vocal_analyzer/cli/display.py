"""Rich terminal display for analysis results."""

from __future__ import annotations

import json
from datetime import datetime
from typing import NotRequired, TypedDict

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from vocal_analyzer.cli._voice_quality_render import format_hnr, voice_quality_render_parts
from vocal_analyzer.engine.method_versions import method_version
from vocal_analyzer.engine.vowel_labels import vowel_class_label
from vocal_analyzer.models.profiles import VoiceGoalProfile, get_profile
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
    MetricRanges,
)
from vocal_analyzer.models.results import AnalysisResult
from vocal_analyzer.summaries.metric_registry import (
    MetricCategory,
    MetricDisplay,
    build_metric_displays,
)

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
    hnr: float | None
    analysis_method_version: NotRequired[str | dict[str, str]]
    formant_dispersion_hz: NotRequired[float | None]
    spectral_tilt: NotRequired[float | None]


def _format_optional_hz(value: float | None, *, precision: int = 1) -> str:
    """Format a possibly-missing formant value for terminal or markdown output."""
    return f"{value:.{precision}f} Hz" if value is not None else "unavailable"


def safe_strftime(raw: str, fmt: str) -> str:
    """Format an ISO timestamp, falling back to the raw string if it won't parse.

    A hand-edited or schema-drifted saved session can carry a malformed
    ``timestamp``/``recording_date``; a bare ``datetime.fromisoformat`` would
    crash the whole render, so degrade to showing the stored value verbatim.
    """
    try:
        return datetime.fromisoformat(raw).strftime(fmt)
    except (ValueError, TypeError):
        return raw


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

    # Rounding (and the min-1 floors) could push masc+andro past BAR_WIDTH,
    # rendering an over-wide bar with a negative feminine remainder. Cap each
    # segment so the remainder is never negative and the three always sum to
    # exactly BAR_WIDTH.
    masc_chars = max(1, min(round(masc_width * BAR_WIDTH), BAR_WIDTH - 2))
    andro_chars = max(1, min(round(andro_width * BAR_WIDTH), BAR_WIDTH - 1 - masc_chars))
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


def render_analysis(
    result: AnalysisResult,
    summary: str,
    *,
    metrics: list[MetricDisplay] | None = None,
) -> None:
    """Render the full analysis to the terminal.

    ``metrics`` is the canonical metric registry payload — when omitted,
    :func:`build_metric_displays` is invoked on ``result``.
    """
    if metrics is None:
        metrics = build_metric_displays(result)

    console.print()

    # Header
    if result.audio_info.recording_date:
        recorded = safe_strftime(result.audio_info.recording_date, "%Y-%m-%d")
        recorded_line = f"Recorded: {recorded} | "
    else:
        recorded_line = ""
    analyzed_str = safe_strftime(result.timestamp, "%Y-%m-%d")
    profile = get_profile(result.goal_profile)
    goal_label = (
        profile.display_name
        if profile.key == "custom_tracking_only" or any(m.classification for m in metrics)
        else "Personal tracking"
    )
    console.print(
        Panel(
            f"[bold]Voice Analysis Results[/bold]\n"
            f"File: {result.audio_info.file_path}\n"
            f"{recorded_line}Analyzed: {analyzed_str}\n"
            f"Duration: {result.audio_info.duration_seconds:.1f}s | "
            f"Sample rate: {result.audio_info.sample_rate} Hz | "
            f"Voiced: {result.pitch.percentage_voiced:.0%}\n"
            f"Goal: {goal_label}",
            border_style="bright_cyan",
        )
    )

    # Metrics table with range bars (PRIMARY classified metrics only)
    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Metric", width=28)
    table.add_column("Value", width=10, justify="right")
    table.add_column("Range", width=14, justify="center")
    table.add_column("Spectrum", width=BAR_WIDTH + 2)

    # Match primary metrics to their reference bands by stable key rather
    # than by display label, so relabeling (e.g. "Resonance Proxy (Formant
    # Dispersion)") doesn't break the lookup.
    ranges_by_key = {
        "f0": PITCH_RANGES,
        "formant_dispersion": FORMANT_DISPERSION_RANGES,
    }
    primary_rows: list[tuple[MetricDisplay, MetricRanges | None]] = []
    for metric in metrics:
        if metric.category is not MetricCategory.PRIMARY or metric.value is None:
            continue
        # Include rows even when classification is empty (tracking-only
        # profile) — render value-only with a dim "—" for the band columns.
        rng = ranges_by_key.get(metric.key)
        primary_rows.append((metric, rng))

    for metric, ranges in primary_rows:
        label = metric.label
        confidence = metric.extras.get("confidence")
        if isinstance(confidence, str) and confidence != "high":
            # Use parentheses rather than square brackets so the
            # label is not interpreted as Rich markup.
            label = f"{label} ({confidence} confidence)"
        bar: str | Text
        classification: str | Text
        # ``metric.value`` is non-None here: rows with a None value were skipped
        # when ``primary_rows`` was built above.
        if metric.classification and ranges is not None and metric.value is not None:
            bar = _render_range_bar(metric.value, ranges)
            classification = _format_classification(metric.classification)
        else:
            bar = ""
            classification = "[dim]—[/dim]"
        table.add_row(
            label,
            f"{metric.value:.1f} {metric.unit}",
            classification,
            bar,
        )

    console.print(table)

    # Reference-band legend. The segments describe the band an acoustic
    # cue falls within, not a classification of the speaker. Only shown when
    # at least one row actually rendered a band — with gender coding off
    # (show_classification=false / tracking-only profile) the legend would
    # describe bands no row displays.
    if any(metric.classification for metric, _rng in primary_rows):
        legend = Text()
        legend.append("  Reference bands:  ", style="dim")
        legend.append("━━ ", style="blue")
        legend.append("Masculine  ", style="dim")
        legend.append("━━ ", style="yellow")
        legend.append("Androgynous  ", style="dim")
        legend.append("━━ ", style="magenta")
        legend.append("Feminine  ", style="dim")
        legend.append("◆ ", style="bold white")
        legend.append("= your cue", style="dim")
        console.print(legend)
    console.print()

    coherence_metric = next(
        (m for m in metrics if m.category is MetricCategory.COHERENCE),
        None,
    )
    if coherence_metric is not None:
        console.print("[bold]Coherence[/bold]")
        confidence = coherence_metric.extras.get("confidence")
        suffix = (
            f" ({confidence} confidence)"
            if isinstance(confidence, str) and confidence != "high"
            else ""
        )
        console.print(f"  {coherence_metric.label}: {coherence_metric.formatted_value}{suffix}")
        console.print()

    if result.pitch.std_dev_semitones is not None:
        console.print(
            "[bold]Pitch Expressiveness[/bold] "
            f"{result.pitch.std_dev_semitones:.1f} ST (semitone SD around your median pitch)"
        )
        console.print()

    if result.pitch.p5_hz is not None and result.pitch.p95_hz is not None:
        iqr_part = f" (IQR {result.pitch.iqr_hz:.0f} Hz)" if result.pitch.iqr_hz is not None else ""
        console.print(
            "[bold]F0 Distribution[/bold] "
            f"{result.pitch.p5_hz:.0f} / "
            f"{result.pitch.median:.0f} / "
            f"{result.pitch.p95_hz:.0f} Hz"
            f"{iqr_part}"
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
    ) = voice_quality_render_parts(result)
    cpps_part = ""
    if result.voice_quality is not None and result.voice_quality.cpps_db is not None:
        cpps_part = f" | CPPS {result.voice_quality.cpps_db:.1f} dB"
    console.print(
        f"  {voice_quality_label} {voice_quality_value} | HNR {format_hnr(result)}{cpps_part}"
    )
    if voice_quality_note is not None:
        console.print(f"  [dim]{voice_quality_note}[/dim]")
    if result.voice_quality is not None:
        ltas_parts: list[str] = []
        if result.voice_quality.alpha_ratio_db is not None:
            ltas_parts.append(f"alpha {result.voice_quality.alpha_ratio_db:.1f} dB")
        if result.voice_quality.hammarberg_index_db is not None:
            ltas_parts.append(f"Hammarberg {result.voice_quality.hammarberg_index_db:.1f} dB")
        if result.voice_quality.spectral_slope_db_per_oct is not None:
            ltas_parts.append(f"slope {result.voice_quality.spectral_slope_db_per_oct:.1f} dB/oct")
        if ltas_parts:
            console.print("  LTAS: " + " | ".join(ltas_parts))
        perturbation_parts: list[str] = []
        if result.voice_quality.jitter_local_percent is not None:
            perturbation_parts.append(f"jitter {result.voice_quality.jitter_local_percent:.3f}%")
        if result.voice_quality.shimmer_local_percent is not None:
            perturbation_parts.append(f"shimmer {result.voice_quality.shimmer_local_percent:.3f}%")
        if perturbation_parts:
            console.print("  Perturbation: " + " | ".join(perturbation_parts))
    console.print()

    if result.sibilants is not None:
        sibilants = result.sibilants
        confidence = result.metric_evidence.get("sibilants")
        suffix = (
            f" ({confidence.confidence} confidence)"
            if confidence is not None and confidence.confidence != "high"
            else ""
        )
        console.print("[bold]Sibilant-Like Fricatives[/bold]")
        console.print(
            f"  CoG {sibilants.center_of_gravity_hz:.0f} Hz"
            f" | spread {sibilants.spread_hz:.0f} Hz"
            f" | skew {sibilants.skewness:.3f}"
            f" | kurtosis {sibilants.kurtosis:.3f}"
            f" | {sibilants.segment_count} segment"
            f"{'s' if sibilants.segment_count != 1 else ''}"
            f" ({sibilants.method})"
            f"{suffix}"
        )
        console.print()

    if result.speaker_similarity is not None:
        ss = result.speaker_similarity
        console.print("[bold]Speaker Similarity[/bold] [dim](descriptive cue)[/dim]")
        console.print(
            f"  cosine {ss.cosine_similarity:.3f}"
            f" vs [bold]{ss.reference_name}[/bold]"
            f" | model {ss.embedding_model_name}@{ss.embedding_model_version}"
        )
        console.print(
            "  [dim]Tracking cue against your own enrolled reference — "
            "not speaker verification, not a judgement.[/dim]"
        )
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
            vowel_label = vowel_class_label(vs.vowel_class)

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

    # The Summary panel is data-only prose; per-metric guidance lives in the
    # metric tooltips.
    console.print(Panel(summary, title="Summary", border_style="green"))


def render_json(result: AnalysisResult) -> None:
    """Render analysis result as JSON to stdout."""
    console.print_json(json.dumps(result.to_dict(), indent=2))


def render_comparison(
    label_a: str,
    result_a: AnalysisResult,
    label_b: str,
    result_b: AnalysisResult,
    *,
    goal_profile: VoiceGoalProfile | None = None,
) -> None:
    """Render a side-by-side comparison of two analysis results."""

    profile = goal_profile or get_profile(result_b.goal_profile)

    def _format_change(delta: float, unit: str) -> str:
        if delta > 0:
            return f"[dim]▲ +{delta:.1f} {unit}[/dim]"
        if delta < 0:
            return f"[dim]▼ {delta:.1f} {unit}[/dim]"
        return f"[dim]- 0.0 {unit}[/dim]"

    def _comparison_formants(
        result: AnalysisResult,
    ) -> tuple[tuple[float | None, float | None, float | None], str]:
        """Return F1-F3 and the path prefix their method versions are stamped under."""
        if result.formants.whole_recording is not None:
            whole = result.formants.whole_recording
            return (whole.f1_median, whole.f2_median, whole.f3_median), "formants."
        if result.formants.per_vowel is not None:
            aggregate = result.formants.per_vowel.aggregate
            return (
                (aggregate.f1_median, aggregate.f2_median, aggregate.f3_median),
                "formants.per_vowel.aggregate.",
            )
        return (None, None, None), "formants."

    console.print()
    console.print(
        Panel(
            f"[bold]Comparing[/bold]: {label_a} vs {label_b}",
            border_style="bright_cyan",
        )
    )

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Metric", width=28)
    table.add_column(label_a, width=14, justify="right")
    table.add_column(label_b, width=14, justify="right")
    table.add_column("Change", width=14, justify="right")

    a, b = result_a, result_b

    def _method_changed(path_a: str, path_b: str | None = None) -> bool:
        return method_version(a.analysis_method_version, path_a) != method_version(
            b.analysis_method_version, path_b or path_a
        )

    (a_f1, a_f2, a_f3), a_formant_prefix = _comparison_formants(a)
    (b_f1, b_f2, b_f3), b_formant_prefix = _comparison_formants(b)
    formant_changed = {
        field: _method_changed(a_formant_prefix + field, b_formant_prefix + field)
        for field in ("f1_median", "f2_median", "f3_median")
    }
    comparisons = [
        (
            "Pitch (F0 median)",
            a.pitch.median,
            b.pitch.median,
            "Hz",
            "pitch",
            _method_changed("pitch.median"),
        ),
        (
            "Pitch Expressiveness",
            a.pitch.std_dev_semitones,
            b.pitch.std_dev_semitones,
            "ST",
            None,
            _method_changed("pitch.std_dev_semitones"),
        ),
        (
            "Formant Dispersion",
            a.formants.formant_dispersion_hz,
            b.formants.formant_dispersion_hz,
            "Hz",
            "resonance",
            _method_changed("formants.formant_dispersion_hz"),
        ),
        (
            "Spectral Tilt (H1-H2)",
            a.spectral_tilt,
            b.spectral_tilt,
            "dB",
            None,
            _method_changed("voice_quality.raw_h1_h2_db"),
        ),
        (
            "Estimated VTL",
            a.formants.vtl_cm,
            b.formants.vtl_cm,
            "cm",
            None,
            _method_changed("formants.vtl_cm"),
        ),
        ("F1 median", a_f1, b_f1, "Hz", None, formant_changed["f1_median"]),
        ("F2 median", a_f2, b_f2, "Hz", None, formant_changed["f2_median"]),
        ("F3 median", a_f3, b_f3, "Hz", None, formant_changed["f3_median"]),
        (
            "HNR",
            a.harmonicity.mean_hnr_db,
            b.harmonicity.mean_hnr_db,
            "dB",
            None,
            _method_changed("harmonicity.mean_hnr_db"),
        ),
        (
            "CPPS",
            a.voice_quality.cpps_db if a.voice_quality is not None else None,
            b.voice_quality.cpps_db if b.voice_quality is not None else None,
            "dB",
            None,
            _method_changed("voice_quality.cpps_db"),
        ),
    ]

    for name, val_a, val_b, unit, metric_key, method_changed in comparisons:
        if val_a is None or val_b is None:
            display_a = "—"
            display_b = "—"
            if val_a is not None:
                display_a = f"{val_a:.1f} {unit}"
            if val_b is not None:
                display_b = f"{val_b:.1f} {unit}"
            if name in {"F3 median", "HNR"}:
                if val_a is None:
                    display_a = "unavailable"
                if val_b is None:
                    display_b = "unavailable"
            arrow = "[dim]N/A[/dim]"
        else:
            delta = val_b - val_a
            display_a = f"{val_a:.1f} {unit}"
            display_b = f"{val_b:.1f} {unit}"
            band = profile.target_bands.get(metric_key) if metric_key else None
            arrow = _format_change(delta, unit)
            if band is not None and profile.classify_metrics:
                distance_a = max(band.low - val_a, val_a - band.high, 0)
                distance_b = max(band.low - val_b, val_b - band.high, 0)
                if distance_a != distance_b:
                    color = "green" if distance_b < distance_a else "red"
                    arrow = arrow.replace("[dim]", f"[{color}]").replace("[/dim]", f"[/{color}]")

        if method_changed:
            arrow = "[yellow]Method changed[/yellow]"
        table.add_row(
            name,
            display_a,
            display_b,
            arrow,
        )

    console.print(table)
    console.print()


def render_history(
    sessions: list[HistoryRow], *, goal_profile: VoiceGoalProfile | None = None
) -> None:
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

    profile = goal_profile or get_profile("feminine_reference")
    any_marked = False
    previous_rows: list[HistoryRow | None] = [None, *sessions]
    for i, (previous, session) in enumerate(zip(previous_rows, sessions, strict=False), 1):
        pitch_class = PITCH_RANGES.classify(session["pitch_median"])
        dispersion = session.get("formant_dispersion_hz")
        spectral_tilt = session.get("spectral_tilt")
        dispersion_text = Text("unavailable", style="dim")
        spectral_tilt_text = Text("unavailable", style="dim")
        if dispersion is not None:
            dispersion_class = FORMANT_DISPERSION_RANGES.classify(dispersion)
            dispersion_text = Text(
                f"{dispersion:.0f} Hz",
                style=COLORS[dispersion_class] if "resonance" in profile.classify_metrics else "",
            )
        if spectral_tilt is not None:
            spectral_tilt_text = Text(f"{spectral_tilt:.1f} dB")

        cells = [
            (
                Text(
                    f"{session['pitch_median']:.0f} Hz",
                    style=COLORS[pitch_class] if "pitch" in profile.classify_metrics else "",
                ),
                "pitch.median",
            ),
            (dispersion_text, "formants.formant_dispersion_hz"),
            (spectral_tilt_text, "voice_quality.raw_h1_h2_db"),
            (
                Text(f"{session['hnr']:.1f} dB" if session["hnr"] is not None else "unavailable"),
                "harmonicity.mean_hnr_db",
            ),
        ]
        for text, path in cells:
            if previous is not None and method_version(
                previous.get("analysis_method_version"), path
            ) != method_version(session.get("analysis_method_version"), path):
                text.append("*", style="yellow")
                any_marked = True

        table.add_row(
            str(i),
            session["date"],
            session.get("label", "—"),
            *(text for text, _ in cells),
        )

    console.print(table)
    if any_marked:
        console.print("[yellow]*[/yellow] Analysis method differs from the row above.")
    console.print()


def render_markdown(
    result: AnalysisResult,
    summary: str,
    *,
    label: str | None = None,
    metrics: list[MetricDisplay] | None = None,
) -> str:
    """Render the full analysis as a markdown document.

    Returns the markdown string; the caller is responsible for writing it
    to disk. ``metrics`` defaults to :func:`build_metric_displays` on
    ``result`` — pass it explicitly when the caller already has it.
    """
    if metrics is None:
        metrics = build_metric_displays(result)

    analyzed_str = safe_strftime(result.timestamp, "%Y-%m-%d")

    if result.audio_info.recording_date:
        title_date = safe_strftime(result.audio_info.recording_date, "%Y.%m.%d")
        recorded_str = safe_strftime(result.audio_info.recording_date, "%Y-%m-%d")
    else:
        title_date = safe_strftime(result.timestamp, "%Y.%m.%d")
        recorded_str = "unknown"

    title = f"# Voice Analysis — {title_date}"
    if label:
        title += f" {label}"

    profile = get_profile(result.goal_profile)
    goal_label = (
        profile.display_name
        if profile.key == "custom_tracking_only" or any(m.classification for m in metrics)
        else "Personal tracking"
    )
    lines: list[str] = [
        title,
        "",
        f"**File:** `{result.audio_info.file_path}`  ",
        f"**Recorded:** {recorded_str}  ",
        f"**Analyzed:** {analyzed_str}  ",
        f"**Goal:** {goal_label}  ",
        f"**Duration:** {result.audio_info.duration_seconds:.1f}s | "
        f"**Sample rate:** {result.audio_info.sample_rate} Hz | "
        f"**Voiced:** {result.pitch.percentage_voiced:.0%}",
        "",
        "---",
    ]

    # The summary table is intentionally limited to classified PRIMARY
    # metrics. Descriptive metrics like Pitch Expressiveness live in the
    # Detailed Results blocks below. With gender coding off
    # (show_classification=false / tracking-only profile) no row classifies,
    # so the whole section is omitted rather than rendering a bare header.
    metric_rows = [
        f"| {metric.label} "
        f"| {metric.value:.1f} {metric.unit} "
        f"| {metric.classification.capitalize()} |"
        for metric in metrics
        if metric.category is MetricCategory.PRIMARY
        and metric.classification
        and metric.value is not None
    ]
    if metric_rows:
        lines += [
            "",
            "## Metrics",
            "",
            "| Metric | Value | Classification |",
            "|--------|------:|:--------------:|",
            *metric_rows,
        ]

    lines += [
        "",
        "## Detailed Results",
        "",
        "### Pitch (F0)",
        f"- **Mean:** {result.pitch.mean:.1f} Hz",
        f"- **Median:** {result.pitch.median:.1f} Hz",
        f"- **Range:** {next(m.formatted_value for m in metrics if m.key == 'pitch_range')}",
        (
            f"- **Habitual lower limit (5th pct):** {result.pitch.p5_hz:.1f} Hz"
            if result.pitch.p5_hz is not None
            else "- **Habitual lower limit (5th pct):** unavailable in this saved result"
        ),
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
            vowel_label = vowel_class_label(vs.vowel_class)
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
    ) = voice_quality_render_parts(result)
    lines += [
        f"- **{voice_quality_label}:** {voice_quality_value}",
        *(
            [f"- **Voice-quality note:** {voice_quality_note}"]
            if voice_quality_note is not None
            else []
        ),
        f"- **HNR:** {format_hnr(result)}",
        *(
            [f"- **CPPS:** {result.voice_quality.cpps_db:.1f} dB"]
            if result.voice_quality is not None and result.voice_quality.cpps_db is not None
            else []
        ),
        *(
            [f"- **Local jitter:** {result.voice_quality.jitter_local_percent:.3f}%"]
            if (
                result.voice_quality is not None
                and result.voice_quality.jitter_local_percent is not None
            )
            else []
        ),
        *(
            [f"- **Local shimmer:** {result.voice_quality.shimmer_local_percent:.3f}%"]
            if (
                result.voice_quality is not None
                and result.voice_quality.shimmer_local_percent is not None
            )
            else []
        ),
    ]

    if result.sibilants is not None:
        sibilants = result.sibilants
        lines += [
            "",
            "### Sibilant-Like Fricatives",
            f"- **CoG:** {sibilants.center_of_gravity_hz:.0f} Hz",
            f"- **Spread:** {sibilants.spread_hz:.0f} Hz",
            f"- **Skewness:** {sibilants.skewness:.3f}",
            f"- **Kurtosis:** {sibilants.kurtosis:.3f}",
            (
                f"- **Coverage:** {sibilants.segment_count} segment"
                f"{'s' if sibilants.segment_count != 1 else ''}, "
                f"{sibilants.total_duration_s:.3f} s ({sibilants.method})"
            ),
        ]

    if result.speaker_similarity is not None:
        ss = result.speaker_similarity
        lines += [
            "",
            "### Speaker Similarity (Descriptive Cue)",
            f"- **Cosine similarity:** {ss.cosine_similarity:.3f}",
            f"- **Reference:** `{ss.reference_name}`",
            (f"- **Model:** {ss.embedding_model_name}@{ss.embedding_model_version}"),
            "- _Descriptive tracking cue against your own enrolled reference. "
            "Not speaker verification, not a judgement, and not a substitute "
            "for acoustic measures._",
        ]

    lines += [
        "",
        # The Summary panel is data-only prose; per-metric guidance lives in
        # the metric tooltips.
        "## Summary",
        "",
        summary,
        "",
    ]

    return "\n".join(lines)
