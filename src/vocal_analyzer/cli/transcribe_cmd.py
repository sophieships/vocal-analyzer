"""The 'transcribe' CLI command — Whisper-powered transcription with per-word formants."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.config import load_config
from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.install_hints import INSTALL_ALL_EXTRAS

# engine.transcription is import-light (no parselmouth) and its SUPPORTED_*
# tuples are used in the option help below, so it stays at module scope. The
# parselmouth-backed engine.audio / engine.pitch imports are deferred into the
# command body so importing this module (and cli.app) stays light.
from vocal_analyzer.engine.transcription import (
    SUPPORTED_BACKENDS,
    SUPPORTED_MODELS,
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult


def transcribe(
    audio_file: Annotated[
        Path,
        typer.Argument(help="Path to a WAV or MP3 audio file to transcribe."),
    ],
    model: Annotated[
        str | None,
        typer.Option(
            "--model",
            "-m",
            help=(
                f"Whisper model size ({', '.join(SUPPORTED_MODELS)}). "
                "Larger models are more accurate but slower to download and run. "
                "Defaults to the persisted user config "
                "(see `vocal-analyzer config show`)."
            ),
        ),
    ] = None,
    backend: Annotated[
        str | None,
        typer.Option(
            "--backend",
            help=(
                f"Whisper backend ({', '.join(SUPPORTED_BACKENDS)}). "
                "Defaults to the persisted user config."
            ),
        ),
    ] = None,
    max_formant: Annotated[
        float | None,
        typer.Option(
            help=(
                "Optional maximum formant frequency in Hz. "
                "Leave unset to select the same optimal ceiling as full analysis."
            )
        ),
    ] = None,
    output_format: Annotated[
        str,
        typer.Option("--format", "-f", help="Output format: rich or json."),
    ] = "rich",
) -> None:
    """Transcribe a recording with Whisper and show per-word formant analysis.

    Requires the optional whisper dependency; install it with ``make sync``.
    """
    from vocal_analyzer.engine.analyzer import AnalysisConfig, prepare_analysis_workspace
    from vocal_analyzer.engine.audio import AudioLoadError, AudioTooShortError, load_audio
    from vocal_analyzer.engine.transcription import transcribe_audio
    from vocal_analyzer.engine.vowel_formants import extract_segment_formants

    user_config = load_config()
    if model is None:
        model = user_config.whisper_model
    if backend is None:
        backend = user_config.whisper_backend

    try:
        try:
            transcript = transcribe_audio(audio_file, model_name=model, backend=backend)
        except WhisperNotAvailableError as e:
            console.print(f"[red]Error:[/red] {e}")
            raise typer.Exit(1) from None

        try:
            sound = load_audio(audio_file)
        except (AudioLoadError, AudioTooShortError) as e:
            console.print(f"[red]Error:[/red] {e}")
            raise typer.Exit(1) from None

        workspace = prepare_analysis_workspace(
            sound, config=AnalysisConfig(max_formant=max_formant), file_path=str(audio_file)
        )
        vowel_formants = extract_segment_formants(
            workspace.sound,
            transcript.segments,
            workspace.voiced_info.voiced_times,
            max_formant=workspace.selected_formant_ceiling_hz,
            pitch_median_hz=workspace.pitch_result.median,
            formant_obj=(
                workspace.formant_analysis.formant
                if workspace.formant_analysis is not None
                else None
            ),
            ceiling_hz=workspace.selected_formant_ceiling_hz,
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
    except typer.Exit:
        # Specific failures already printed a friendly message above; let
        # them propagate so the exit code is preserved.
        raise
    except TranscriptionPayloadError as e:
        console.print(
            "[red]Error:[/red] Whisper returned an unexpected payload format. "
            "This usually means faster-whisper is out of sync with the analyzer; "
            f"reinstall with {INSTALL_ALL_EXTRAS}.\n"
            f"  Details: {e}"
        )
        raise typer.Exit(1) from None
    except Exception as e:
        # Catch-all so an unexpected error in the engine produces a clean
        # one-line error and exit code 1, not a multi-screen Python
        # traceback. The exception type is included for debuggability.
        console.print(
            f"[red]Error:[/red] Transcription failed unexpectedly ({type(e).__name__}): {e}"
        )
        raise typer.Exit(1) from None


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
    table.add_column("F2 (Hz)", width=10, justify="right")
    table.add_column("F3 (Hz)", width=10, justify="right")

    for vf in transcript.vowel_formants:
        table.add_row(
            vf.segment.text,
            f"{vf.segment.start:.2f}-{vf.segment.end:.2f}s",
            f"{vf.f1_median:.0f}" if vf.f1_median is not None else "—",
            f"{vf.f2_median:.0f}" if vf.f2_median is not None else "—",
            f"{vf.f3_median:.0f}" if vf.f3_median is not None else "—",
        )

    console.print(table)
    console.print()

    total = len(transcript.vowel_formants)

    if total > 0:
        console.print("[bold]Resonance Summary[/bold]")
        console.print(f"  Measured vowel-formant windows: {total}")
        console.print()
        console.print(
            "[dim]Tip: Treat these per-word F1/F2/F3 values as descriptive resonance "
            "detail, not gender labels. Compare similar vowels over time to see whether "
            "your brighter, more forward placements are becoming easier to repeat.[/dim]"
        )
        console.print()
