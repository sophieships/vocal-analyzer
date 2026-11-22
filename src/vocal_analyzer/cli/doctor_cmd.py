"""The 'doctor' CLI command — report which optional capabilities are installed.

A partial ``uv sync`` silently lacks whisper transcription or WeSpeaker
similarity; nothing else reports what is actually available. ``doctor`` prints a
per-capability status table with the exact install hint for anything missing,
using :func:`importlib.util.find_spec` so it never imports (or fails on) an
optional dependency. It always exits 0 — it is a report, not a gate.
"""

from __future__ import annotations

import importlib.util
import platform
import shutil

from rich.table import Table

from vocal_analyzer.capabilities import wespeaker_model_present
from vocal_analyzer.cli.display import console
from vocal_analyzer.config import load_config
from vocal_analyzer.engine.install_hints import INSTALL_ALL_EXTRAS, WESPEAKER_MODEL_HINT
from vocal_analyzer.engine.transcription import resolve_whisper_backend
from vocal_analyzer.engine.transcription_errors import WhisperNotAvailableError
from vocal_analyzer.engine.whisper_models import WHISPER_DOWNLOAD_SIZES, cached_whisper_model

_FFMPEG_MISSING = (
    "install ffmpeg via your OS package manager. Without it .m4a files cannot be "
    "read and MLX transcription fails."
)


def _module_installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _status(ok: bool) -> str:
    return "[green]available[/green]" if ok else "[yellow]missing[/yellow]"


def _add_whisper_model_row(table: Table, *, transcription_installed: bool) -> None:
    """Whether the configured Whisper model's files are in the local Hugging Face cache."""
    config = load_config()
    model = config.whisper_model
    label = f"transcription — Whisper model {model!r}"
    if not transcription_installed:
        table.add_row(label, "[dim]n/a[/dim]", "[dim]install transcription first[/dim]")
        return
    try:
        backend = resolve_whisper_backend(config.whisper_backend)
    except WhisperNotAvailableError as exc:
        table.add_row(label, "[dim]n/a[/dim]", str(exc))
        return
    present = cached_whisper_model(backend, model) is not None
    table.add_row(
        f"transcription — {backend} model {model!r}",
        _status(present),
        ""
        if present
        else (
            f"uv run vocal-analyzer warm-whisper --model {model}. Without it the next "
            f"transcription first downloads about {WHISPER_DOWNLOAD_SIZES[model]} from "
            "Hugging Face."
        ),
    )


def doctor() -> None:
    """Report installed optional capabilities and how to enable the missing ones."""
    console.print()
    console.print(
        f"[bold]vocal-analyzer doctor[/bold]  ·  Python {platform.python_version()} "
        f"on {platform.platform()}"
    )

    table = Table(show_header=True, header_style="bold", expand=True)
    table.add_column("Capability")
    table.add_column("Status", width=12)
    table.add_column("Enable with")

    ffmpeg_ok = shutil.which("ffmpeg") is not None
    table.add_row(
        "ffmpeg (audio decode)",
        _status(ffmpeg_ok),
        "" if ffmpeg_ok else _FFMPEG_MISSING,
    )

    web_ok = _module_installed("fastapi") and _module_installed("uvicorn")
    table.add_row(
        "web UI (fastapi + uvicorn)", _status(web_ok), "" if web_ok else INSTALL_ALL_EXTRAS
    )

    faster_ok = _module_installed("faster_whisper")
    table.add_row(
        "transcription — faster-whisper",
        _status(faster_ok),
        "" if faster_ok else INSTALL_ALL_EXTRAS,
    )

    mlx_installed = _module_installed("mlx_whisper")
    is_apple = platform.system() == "Darwin" and platform.machine() == "arm64"
    if is_apple:
        table.add_row(
            "transcription — MLX (Apple Silicon)",
            _status(mlx_installed),
            "" if mlx_installed else INSTALL_ALL_EXTRAS,
        )
    else:
        table.add_row(
            "transcription — MLX (Apple Silicon)",
            "[dim]n/a[/dim]",
            "[dim]only on darwin/arm64[/dim]",
        )

    onnx_ok = _module_installed("onnxruntime")
    table.add_row(
        "speaker similarity — onnxruntime",
        _status(onnx_ok),
        "" if onnx_ok else INSTALL_ALL_EXTRAS,
    )

    model_ok = wespeaker_model_present()
    table.add_row(
        "speaker similarity — WeSpeaker model",
        _status(model_ok),
        "" if model_ok else WESPEAKER_MODEL_HINT,
    )

    _add_whisper_model_row(table, transcription_installed=faster_ok or mlx_installed)

    console.print(table)
    console.print(
        "[dim]Missing an extra? The Enable-with column shows the exact command. "
        "'make sync' installs every extra at once.[/dim]"
    )
    # A report, never a gate: returning None exits 0 regardless of what's missing.


__all__ = ["doctor"]
