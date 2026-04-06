"""The 'analyze' CLI command."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console, render_analysis, render_json, render_markdown
from vocal_analyzer.cli.html_report import render_html
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file
from vocal_analyzer.engine.audio import AudioLoadError, AudioTooShortError, UnusableAudioError
from vocal_analyzer.engine.formants import FormantAnalysisMode
from vocal_analyzer.summaries.interpreter import generate_summary, interpret_result


def _derive_md_path(audio_file: Path) -> Path:
    """Derive a markdown output path from the audio file path."""
    return audio_file.with_name(audio_file.stem + "_analysis.md")


def _derive_html_path(audio_file: Path) -> Path:
    """Derive an HTML output path from the audio file path."""
    return audio_file.with_name(audio_file.stem + "_analysis.html")


def analyze(
    audio_file: Annotated[
        Path,
        typer.Argument(help="Path to a WAV or MP3 audio file to analyze."),
    ],
    label: Annotated[
        str | None,
        typer.Option("--label", "-l", help="Label for this session (e.g. 'week 3 practice')."),
    ] = None,
    pitch_floor: Annotated[
        float,
        typer.Option(help="Pitch floor in Hz for F0 detection."),
    ] = 75.0,
    pitch_ceiling: Annotated[
        float,
        typer.Option(help="Pitch ceiling in Hz for F0 detection."),
    ] = 600.0,
    max_formant: Annotated[
        float | None,
        typer.Option(
            help=(
                "Optional maximum formant frequency in Hz. "
                "Leave unset to use corridor optimization when voiced frames are available, "
                "otherwise fall back to the legacy pitch-guided heuristic."
            )
        ),
    ] = None,
    formant_mode: Annotated[
        FormantAnalysisMode,
        typer.Option(
            "--formant-mode",
            help="Formant analysis mode: whole, per_vowel, or both.",
        ),
    ] = "both",
    no_save: Annotated[
        bool,
        typer.Option("--no-save", help="Don't save this analysis to history."),
    ] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: rich, json, md, or html."),
    ] = "rich",
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output file path for md or html format."),
    ] = None,
) -> None:
    """Analyze a voice recording and show where you fall on the gender perception spectrum."""
    if output is not None and output_format not in ("md", "html"):
        console.print("[red]Error:[/red] --output is only supported with --format md or html")
        raise typer.Exit(1)

    try:
        config = AnalysisConfig(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            max_formant=max_formant,
            formant_mode=formant_mode,
        )
        result = analyze_file(audio_file, config=config)
    except AudioLoadError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None
    except AudioTooShortError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None
    except UnusableAudioError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    if output_format == "json":
        render_json(result)
    elif output_format == "md":
        insights = interpret_result(result)
        summary = generate_summary(result, insights)
        md_content = render_markdown(result, insights, summary, label=label)
        out_path = output or _derive_md_path(audio_file)
        out_path.write_text(md_content, encoding="utf-8")
        console.print(f"[green]Analysis saved to:[/green] {out_path}")
    elif output_format == "html":
        insights = interpret_result(result)
        summary = generate_summary(result, insights)
        html_content = render_html(result, insights, summary, label=label)
        out_path = output or _derive_html_path(audio_file)
        out_path.write_text(html_content, encoding="utf-8")
        console.print(f"[green]HTML report saved to:[/green] {out_path}")
    else:
        insights = interpret_result(result)
        summary = generate_summary(result, insights)
        render_analysis(result, insights, summary)

    # Save to history unless --no-save
    if not no_save:
        try:
            from vocal_analyzer.models.session import Session
            from vocal_analyzer.storage.json_storage import JsonStorage

            session = Session.from_result(result, label=label)
            storage = JsonStorage()
            storage.save_session(session)
            console.print(
                f"[dim]Session saved (id: {session.id[:8]}). "
                f"Run 'vocal-analyzer history' to view past sessions.[/dim]"
            )
        except (OSError, json.JSONDecodeError) as e:
            console.print(f"[yellow]Warning:[/yellow] Failed to save session: {e}")
