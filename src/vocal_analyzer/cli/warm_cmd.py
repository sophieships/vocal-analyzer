"""The 'warm-whisper' CLI command — prefetch Whisper weights.

Downloads Whisper weights into the local HF cache ahead of first use,
so native, offline, and Docker installs share one warmup path (Docker's
``make warm-whisper`` runs this code).
"""

from __future__ import annotations

from typing import Annotated

import typer

from vocal_analyzer.cli.config import load_config
from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.engine.transcription import (
    DEFAULT_MODEL,
    WhisperModelName,
    resolve_whisper_backend,
)


def warm_whisper(
    model: Annotated[
        WhisperModelName,
        typer.Option("--model", "-m", help="Whisper model size to prefetch."),
    ] = DEFAULT_MODEL,
) -> None:
    """Download the configured backend's weights for MODEL into the local HF cache.

    Requires the optional whisper dependency; install it with ``make sync``.
    """
    try:
        import huggingface_hub
    except ImportError as exc:
        console.print(
            "[red]Error:[/red] warm-whisper requires the transcribe extra. "
            f"{TRANSCRIPTION_INSTALL_HINT}"
        )
        raise typer.Exit(1) from exc

    backend = resolve_whisper_backend(load_config().whisper_backend)
    if backend == "mlx":
        from vocal_analyzer.engine._whisper_mlx import _model_repo_for_size

        repo_id = _model_repo_for_size(model)
    else:
        repo_id = f"Systran/faster-whisper-{model}"
    console.print(f"Prefetching [bold]{repo_id}[/bold] (this downloads once) ...")
    path = huggingface_hub.snapshot_download(repo_id)
    console.print(f"[green]Cached[/green] {repo_id} at: {path}", soft_wrap=True)


__all__ = ["warm_whisper"]
