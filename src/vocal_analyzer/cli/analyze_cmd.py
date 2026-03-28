"""The 'analyze' CLI command."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console, render_analysis, render_json
from vocal_analyzer.engine.analyzer import AnalysisConfig, analyze_file
from vocal_analyzer.engine.audio import AudioLoadError, AudioTooShortError
from vocal_analyzer.summaries.interpreter import generate_summary, interpret_result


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
        float,
        typer.Option(
            help="Maximum formant frequency in Hz. Use 5500 for feminine, 5000 for masculine."
        ),
    ] = 5500.0,
    no_save: Annotated[
        bool,
        typer.Option("--no-save", help="Don't save this analysis to history."),
    ] = False,
    output_format: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: rich or json."),
    ] = "rich",
) -> None:
    """Analyze a voice recording and show where you fall on the gender perception spectrum."""
    try:
        config = AnalysisConfig(
            pitch_floor=pitch_floor,
            pitch_ceiling=pitch_ceiling,
            max_formant=max_formant,
        )
        result = analyze_file(audio_file, config=config)
    except AudioLoadError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None
    except AudioTooShortError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    if output_format == "json":
        render_json(result)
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
        except Exception as e:
            console.print(f"[yellow]Warning:[/yellow] Failed to save session: {e}")
