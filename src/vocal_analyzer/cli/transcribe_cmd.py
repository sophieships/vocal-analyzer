"""The 'transcribe' CLI command — Whisper-powered transcription with per-word formants."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import COLORS, console
from vocal_analyzer.engine.audio import AudioLoadError, AudioTooShortError
from vocal_analyzer.engine.pitch import extract_pitch
from vocal_analyzer.engine.transcription import (
    DEFAULT_MODEL,
    SUPPORTED_MODELS,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.ranges import F1_RANGES, F2_RANGES
from vocal_analyzer.models.transcription import TranscriptResult


def transcribe(
    audio_file: Annotated[
        Path,
        typer.Argument(help="Path to a WAV or MP3 audio file to transcribe."),
    ],
    model: Annotated[
        str,
        typer.Option(
            "--model",
            "-m",
            help=f"Whisper model size ({', '.join(SUPPORTED_MODELS)}). "
            "Larger models are more accurate but slower to download and run.",
        ),
    ] = DEFAULT_MODEL,
    max_formant: Annotated[
        float | None,
        typer.Option(
            help=(
                "Optional maximum formant frequency in Hz. "
                "Leave unset to auto-select 5000, 5250, or 5500 Hz from pitch."
            )
        ),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: rich or json."),
    ] = "rich",
) -> None:
    """Transcribe a recording with Whisper and show per-word formant analysis.

    Requires the optional whisper dependency:  pip install vocal-analyzer[transcribe]
    """
    from vocal_analyzer.engine.audio import load_audio
    from vocal_analyzer.engine.transcription import transcribe_audio
    from vocal_analyzer.engine.vowel_formants import extract_segment_formants

    try:
        transcript = transcribe_audio(audio_file, model_name=model)
    except WhisperNotAvailableError as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    try:
        sound = load_audio(audio_file)
    except (AudioLoadError, AudioTooShortError) as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1) from None

    try:
        pitch_result, _ = extract_pitch(sound)
    except Exception as e:
        console.print(f"[red]Error:[/red] Pitch extraction failed: {e}")
        raise typer.Exit(1) from None

    vowel_formants = extract_segment_formants(
        sound,
        transcript.segments,
        max_formant=max_formant,
        pitch_median_hz=pitch_result.median,
    )
    result = TranscriptResult(
        full_text=transcript.full_text,
        segments=transcript.segments,
        model_name=transcript.model_name,
        vowel_formants=vowel_formants,
    )

    if output_format == "json":
        console.print_json(json.dumps(result.to_dict(), indent=2))
    else:
        _render_transcription(result)


def _render_transcription(transcript: TranscriptResult) -> None:
    """Render transcription results to the terminal using Rich."""
    from rich.panel import Panel
    from rich.table import Table

    console.print()
    console.print(
        Panel(
            f"[bold]Transcription & Per-Word Formants[/bold]\n"
            f"Model: whisper-{transcript.model_name} | "
            f"Words: {len(transcript.segments)}",
            border_style="bright_cyan",
        )
    )

    console.print(f"\n[bold]Transcript:[/bold] {transcript.full_text}\n")

    if not transcript.vowel_formants:
        console.print("[dim]No per-word formant data available.[/dim]")
        return

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Word", width=16)
    table.add_column("Time", width=14)
    table.add_column("F1 (Hz)", width=10, justify="right")
    table.add_column("F1 Range", width=14, justify="center")
    table.add_column("F2 (Hz)", width=10, justify="right")
    table.add_column("F2 Range", width=14, justify="center")
    table.add_column("F3 (Hz)", width=10, justify="right")

    for vf in transcript.vowel_formants:
        f1_class = F1_RANGES.classify(vf.f1_median) if vf.f1_median is not None else "—"
        f2_class = F2_RANGES.classify(vf.f2_median) if vf.f2_median is not None else "—"

        f1_style = COLORS.get(f1_class, "dim")
        f2_style = COLORS.get(f2_class, "dim")

        table.add_row(
            vf.segment.text,
            f"{vf.segment.start:.2f}-{vf.segment.end:.2f}s",
            f"{vf.f1_median:.0f}" if vf.f1_median is not None else "—",
            f"[{f1_style}]{f1_class.capitalize() if f1_class != '—' else '—'}[/{f1_style}]",
            f"{vf.f2_median:.0f}" if vf.f2_median is not None else "—",
            f"[{f2_style}]{f2_class.capitalize() if f2_class != '—' else '—'}[/{f2_style}]",
            f"{vf.f3_median:.0f}" if vf.f3_median is not None else "—",
        )

    console.print(table)
    console.print()

    feminine_words = [
        vf
        for vf in transcript.vowel_formants
        if vf.f2_median is not None and F2_RANGES.classify(vf.f2_median) == "feminine"
    ]
    masculine_words = [
        vf
        for vf in transcript.vowel_formants
        if vf.f2_median is not None and F2_RANGES.classify(vf.f2_median) == "masculine"
    ]
    total = len(transcript.vowel_formants)

    if total > 0:
        console.print("[bold]Resonance Summary[/bold]")
        console.print(
            f"  Feminine F2:  {len(feminine_words)}/{total} words "
            f"({len(feminine_words) / total:.0%})"
        )
        console.print(
            f"  Masculine F2: {len(masculine_words)}/{total} words "
            f"({len(masculine_words) / total:.0%})"
        )
        console.print()
        console.print(
            "[dim]Tip: Words with high F2 values reflect brighter, more forward "
            "resonance. Notice which vowel sounds land in the feminine range — "
            "these are your strengths to build on.[/dim]"
        )
        console.print()
