"""The 'warm-whisper' CLI command — prefetch faster-whisper weights.

Downloads faster-whisper weights into the local HF cache ahead of first use,
so native, offline, and Docker installs share one warmup path (Docker's
``make warm-whisper`` runs this code).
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
