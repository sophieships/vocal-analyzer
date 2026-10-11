"""CLI commands for speaker-embedding enrollment.

These commands are one deliberate surface for enrolling a reference
embedding. The dashboard and local API expose the same enrollment
concept separately from the normal analyze upload flow.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console

# engine.neural and its cache/manifest submodules are import-light (no
# parselmouth), so they stay at module scope. The parselmouth-backed
# engine.audio and engine.neural.speaker_embedding imports are deferred into the
# functions that use them so importing this module (and cli.app) stays light.
from vocal_analyzer.engine import neural
from vocal_analyzer.engine.install_hints import (
    SPEAKER_SIMILARITY_INSTALL_HINT,
    WESPEAKER_MODEL_HINT,
)
from vocal_analyzer.engine.neural.cache import resolve_model_path
from vocal_analyzer.engine.neural.manifest import WESPEAKER_PREPROCESSING_ID, ModelIntegrityError
from vocal_analyzer.storage.enrollments import (
    Enrollment,
    list_enrollments,
    load_enrollment,
    save_enrollment,
)


class NeuralUnavailableError(RuntimeError):
    """Speaker enrollment needs the optional neural runtime."""


class EnrollmentModelMissingError(FileNotFoundError):
    """The configured speaker-embedding model file is absent."""


def _compute_source_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def enroll_from_audio(
    audio_file: Path,
    *,
    name: str,
    model_path: Path | None = None,
) -> Enrollment:
    """Compute and persist a speaker reference enrollment from an audio file."""
    # Deferred so importing this module (and cli.app) stays free of parselmouth.
    from vocal_analyzer.engine.audio import load_audio
    from vocal_analyzer.engine.neural.speaker_embedding import (
        WESPEAKER_VOXCELEB_RESNET34_MANIFEST,
        compute_speaker_embedding,
    )

    manifest = WESPEAKER_VOXCELEB_RESNET34_MANIFEST
    resolved_model_path = model_path or resolve_model_path(
        manifest.name,
        manifest.version,
        manifest.filename,
    )

    if not neural.is_available():
        raise NeuralUnavailableError(
            f"onnxruntime is not installed. {SPEAKER_SIMILARITY_INSTALL_HINT}"
        )
    if not resolved_model_path.exists():
        raise EnrollmentModelMissingError(
            f"Model file not found at {resolved_model_path}. {WESPEAKER_MODEL_HINT}"
        )

    sound = load_audio(audio_file)
    embedding, model_name, model_version = compute_speaker_embedding(
        sound,
        manifest,
        resolved_model_path,
    )
    save_enrollment(
        name=name,
        embedding=tuple(float(v) for v in embedding),
        embedding_model_name=model_name,
        embedding_model_version=model_version,
        artifact_sha256=manifest.sha256,
        preprocessing_id=WESPEAKER_PREPROCESSING_ID,
        source_path=str(audio_file.resolve()),
        source_sha256=_compute_source_sha256(audio_file),
    )
    return load_enrollment(name)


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
        "This is a descriptive tracking cue against your own reference, "
        "not a judgement or verification."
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
