"""The 'doctor' CLI command — report which optional capabilities are installed.

A partial ``uv sync`` silently lacks whisper transcription or WeSpeaker
similarity; nothing else reports what is actually available. ``doctor`` prints a
per-capability status table with the exact install hint for anything missing,
using :func:`importlib.util.find_spec` so it never imports (or fails on) an
optional dependency. It always exits 0 — it is a report, not a gate.
"""

from __future__ import annotations

import importlib.util
import os
import platform
import shutil
from pathlib import Path

from rich.table import Table

from vocal_analyzer.capabilities import synthesis_capabilities, wespeaker_model_present
from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.install_hints import INSTALL_ALL_EXTRAS, WESPEAKER_MODEL_HINT


def _module_installed(module: str) -> bool:
    try:
        return importlib.util.find_spec(module) is not None
    except (ImportError, ValueError):
        return False


def _whisper_cache_dir() -> Path:
    """Best-effort location of the Hugging Face hub cache faster-whisper uses."""
    if hub := os.environ.get("HF_HUB_CACHE"):
        return Path(hub)
    if home := os.environ.get("HF_HOME"):
        return Path(home) / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def _status(ok: bool) -> str:
    return "[green]available[/green]" if ok else "[yellow]missing[/yellow]"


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
        "" if ffmpeg_ok else "install ffmpeg via your OS package manager",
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

    synthesis_ok = synthesis_capabilities()["klattwerk"]
    table.add_row(
        "synthesis — klattwerk",
        _status(synthesis_ok),
        "" if synthesis_ok else "make sync (private repository access required)",
    )

    cache_dir = _whisper_cache_dir()
    cache_ok = cache_dir.exists()
    table.add_row(
        "whisper model cache",
        _status(cache_ok),
        "" if cache_ok else "uv run vocal-analyzer warm-whisper --model small",
    )

    console.print(table)
    console.print(
        "[dim]Missing an extra? The Enable-with column shows the exact command. "
        "'make sync' installs every extra at once.[/dim]"
    )
    # A report, never a gate: returning None exits 0 regardless of what's missing.


__all__ = ["doctor"]
