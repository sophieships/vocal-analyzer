"""Rich terminal comparison of two analysis results."""

from __future__ import annotations

from rich.panel import Panel
from rich.table import Table

from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.method_versions import method_version
from vocal_analyzer.models.profiles import VoiceGoalProfile, profile_for
from vocal_analyzer.models.results import AnalysisResult


def render_comparison(
    label_a: str,
    result_a: AnalysisResult,
    label_b: str,
    result_b: AnalysisResult,
    *,
    goal_profile: VoiceGoalProfile | None = None,
) -> None:
    """Render a side-by-side comparison of two analysis results."""

    profile = goal_profile or profile_for(result_b.goal_profile)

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
            "Pitch Range",
            a.pitch.range,
            b.pitch.range,
            "Hz",
            None,
            _method_changed("pitch.range"),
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
            "Apparent tract length",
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
            # Rounded as displayed, so a difference that prints as 0.0 is neither a rise nor a fall.
            delta = round(val_b - val_a, 1)
            display_a = f"{val_a:.1f} {unit}"
            display_b = f"{val_b:.1f} {unit}"
            band = profile.target_bands.get(metric_key) if metric_key else None
            arrow = _format_change(delta, unit)
            if band is not None and profile.classify_metrics:
                distance_a = max(band.low - val_a, val_a - band.high, 0)
                distance_b = max(band.low - val_b, val_b - band.high, 0)
                if delta and distance_a != distance_b:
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
