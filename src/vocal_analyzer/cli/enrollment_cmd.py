"""CLI commands for speaker-embedding enrollment.

These commands are one deliberate surface for enrolling a reference
embedding. The dashboard and local API expose the same enrollment
concept separately from the normal analyze upload flow.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console
from vocal_analyzer.engine import neural
from vocal_analyzer.engine.neural.manifest import ModelIntegrityError
from vocal_analyzer.enrollment import (
    EnrollmentModelMissingError,
    NeuralUnavailableError,
    enroll_from_audio,
)
from vocal_analyzer.storage.enrollments import list_enrollments


def enroll_reference(
    audio_file: Annotated[
        Path,
        typer.Argument(help="Audio recording to enroll as a reference."),
    ],
    name: Annotated[
        str,
        typer.Option(
            "--name",
            "-n",
            help=(
                "Short slug identifying this reference. Lowercase letters, "
                "digits, hyphens, and underscores only."
            ),
        ),
    ],
    model_path: Annotated[
        Path | None,
        typer.Option(
            "--model-path",
            help=(
                "Explicit path to the WeSpeaker ONNX file. Defaults to the "
                "manifest-resolved path under the model cache."
            ),
        ),
    ] = None,
) -> None:
    """Enroll an audio recording as a named reference embedding."""
    # Deferred so importing this module (and cli.app) stays free of parselmouth.
    from vocal_analyzer.engine.audio import (
        AudioLoadError,
        AudioTooShortError,
        UnusableAudioError,
    )

    try:
        enrollment = enroll_from_audio(audio_file, name=name, model_path=model_path)
    except (AudioLoadError, AudioTooShortError, UnusableAudioError) as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except NeuralUnavailableError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except EnrollmentModelMissingError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except neural.OnnxRuntimeNotAvailableError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except ModelIntegrityError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except FileNotFoundError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    console.print(f"[green]Enrolled[/green] reference [bold]{name}[/bold] -> {enrollment.name}")
    console.print(
        f"Add [bold]--speaker-reference {enrollment.name}[/bold] to "
        "[bold]vocal-analyzer analyze[/bold] to see how alike a recording and this "
        "reference sound to a speaker-recognition model."
    )


def list_references() -> None:
    """Print the set of enrolled reference embeddings."""
    from rich.table import Table

    enrollments = list_enrollments()
    if not enrollments:
        console.print(
            "[yellow]No enrolled references.[/yellow] "
            "Run [bold]vocal-analyzer enroll-reference AUDIO --name NAME[/bold] "
            "to create one."
        )
        return

    table = Table(title="Enrolled Speaker References")
    table.add_column("Name")
    table.add_column("Model")
    table.add_column("Version")
    table.add_column("Created")
    for e in enrollments:
        table.add_row(
            e.name,
            e.embedding_model_name,
            e.embedding_model_version,
            e.created_at,
        )
    console.print(table)


__all__ = ["enroll_reference", "list_references"]
