"""The 'serve' CLI command — starts the web frontend."""

from __future__ import annotations

from typing import Annotated

import typer

from vocal_analyzer.cli.display import console


def _print_capability_banner() -> None:
    """Warn once at startup when optional web capabilities are missing.

    ``uv sync --extra web`` yields a UI without whisper transcription or
    WeSpeaker similarity and gives no startup signal. Reuse the shared
    capability probes — module checks are find_spec-based and the WeSpeaker
    model check is a cache-file existence probe, so none import the heavy
    optional deps — to echo a single reduced-capability line, not per request.
    """
    from vocal_analyzer.capabilities import (
        speaker_similarity_capabilities,
        transcription_capabilities,
    )

    missing: list[str] = []
    if not any(transcription_capabilities().values()):
        missing.append("whisper transcription (uv sync --extra transcribe)")
    similarity = speaker_similarity_capabilities()
    if not similarity["onnxruntime"] or not similarity["model_present"]:
        missing.append("WeSpeaker speaker similarity (uv sync --extra neural + download the model)")
    if missing:
        console.print(
            "[yellow]Running with reduced capabilities[/yellow] — unavailable: "
            + "; ".join(missing)
            + ".\n  Run 'vocal-analyzer doctor' for the full report."
        )


def serve(
    host: Annotated[
        str,
        typer.Option(help="Host to bind to."),
    ] = "127.0.0.1",
    port: Annotated[
        int,
        typer.Option(help="Port to listen on."),
    ] = 8642,
    no_open: Annotated[
        bool,
        typer.Option("--no-open", help="Don't open the browser automatically."),
    ] = False,
) -> None:
    """Start the web interface for interactive voice analysis.

    Requires the optional web dependency:  uv sync --extra web
    """
    # Import uvicorn and the FastAPI app inside the same guard. If either
    # fails, surface the specific missing module so users can tell a
    # "forgot --extra web" case apart from a transitive failure inside
    # the web stack (e.g. onnxruntime, benchmarks).
    try:
        import uvicorn

        from vocal_analyzer.web.app import create_app
    except ImportError as exc:
        missing = exc.name or str(exc)
        console.print(
            f"[red]Error:[/red] Web dependencies not installed "
            f"(failed to import [bold]{missing}[/bold]).\n"
            "  Install with: uv sync --extra web --extra transcribe --extra neural"
        )
        raise typer.Exit(1) from None

    app = create_app()

    console.print(
        f"[bold]Vocal Analyzer[/bold] web interface starting at [cyan]http://{host}:{port}[/cyan]"
    )
    _print_capability_banner()

    if not no_open:
        import threading
        import webbrowser

        def _open_browser() -> None:
            import time

            time.sleep(1.0)
            webbrowser.open(f"http://{host}:{port}")

        threading.Thread(target=_open_browser, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="warning")
