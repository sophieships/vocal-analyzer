"""The 'warm-whisper' CLI command — prefetch faster-whisper weights.

Model warmup used to be Docker-only, so native/offline installs hit a raw
Hugging Face network error on the first transcription. This command downloads
the weights ahead of time into the local HF cache; Docker's ``make warm-whisper``
now runs this same code path.
"""

from __future__ import annotations

from typing import Annotated

import typer

from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.transcription import DEFAULT_MODEL, WhisperModelName


def warm_whisper(
    model: Annotated[
        WhisperModelName,
        typer.Option("--model", "-m", help="Whisper model size to prefetch."),
    ] = DEFAULT_MODEL,
) -> None:
    """Download the faster-whisper weights for MODEL into the local HF cache.

    Requires the optional whisper dependency:  uv sync --extra transcribe
    """
    try:
        import huggingface_hub
    except ImportError as exc:
        console.print(
            "[red]Error:[/red] warm-whisper requires the transcribe extra. "
            "Install it with: [bold]uv sync --extra transcribe[/bold]"
        )
        raise typer.Exit(1) from exc

    repo_id = f"Systran/faster-whisper-{model}"
    console.print(f"Prefetching [bold]{repo_id}[/bold] (this downloads once) ...")
    path = huggingface_hub.snapshot_download(repo_id)
    console.print(f"[green]Cached[/green] {repo_id} at: {path}", soft_wrap=True)


__all__ = ["warm_whisper"]
