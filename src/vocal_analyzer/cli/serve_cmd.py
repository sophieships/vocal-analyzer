"""The 'serve' CLI command — starts the web frontend."""

from __future__ import annotations

import os
from typing import Annotated

import typer

from vocal_analyzer.cli.display import console
from vocal_analyzer.engine.install_hints import INSTALL_ALL_EXTRAS, WESPEAKER_MODEL_HINT


def _print_capability_banner() -> None:
    """Warn once at startup when optional web capabilities are missing.

    A partial ``uv sync`` yields a UI without whisper transcription or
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
    hints: list[str] = []
    if not any(transcription_capabilities().values()):
        missing.append("whisper transcription")
        hints.append(f"Install with {INSTALL_ALL_EXTRAS}.")
    similarity = speaker_similarity_capabilities()
    if not similarity["onnxruntime"]:
        missing.append("WeSpeaker speaker similarity")
        hints.append(f"Install with {INSTALL_ALL_EXTRAS}.")
    elif not similarity["model_present"]:
        missing.append("WeSpeaker speaker similarity")
        hints.append(WESPEAKER_MODEL_HINT)
    if missing:
        console.print(
            "[yellow]Running with reduced capabilities[/yellow] — unavailable: "
            + "; ".join(missing)
            + "."
            + "".join(f"\n  {hint}" for hint in dict.fromkeys(hints))
            + "\n  Run 'vocal-analyzer doctor' for the full report."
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
    allow_host: Annotated[
        list[str] | None,
        typer.Option(
            "--allow-host",
            help=(
                "Another name requests may use, such as a tailnet name. Repeatable; "
                "added to VOCAL_ALLOWED_HOSTS. Loopback names are always allowed."
            ),
        ),
    ] = None,
) -> None:
    """Start the web interface for interactive voice analysis.

    Requires the optional web dependency; install it with ``make sync``.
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
            f"  Install with {INSTALL_ALL_EXTRAS}."
        )
        raise typer.Exit(1) from None

    from vocal_analyzer.web.security import (
        PUBLISHED_HOST_ENV_VAR,
        SHARED_SECRET_ENV_VAR,
        is_loopback_address,
        load_allowed_hosts,
    )

    app = create_app(allowed_hosts=[*load_allowed_hosts(), *(allow_host or [])], bind_host=host)

    console.print(
        f"[bold]Vocal Analyzer[/bold] web interface starting at [cyan]http://{host}:{port}[/cyan]"
    )
    _print_capability_banner()
    reachable_at = os.environ.get(PUBLISHED_HOST_ENV_VAR) or host
    if app.state.shared_secret is None and not is_loopback_address(reachable_at):
        console.print(
            f"[yellow]Warning:[/yellow] {reachable_at} is reachable from other devices and "
            f"{SHARED_SECRET_ENV_VAR} is not set, so anyone who can reach this port can read, "
            "change and delete your recordings. Bind 127.0.0.1 and use Tailscale, or set "
            f"{SHARED_SECRET_ENV_VAR} (see /docs/remote-access)."
        )

    if not no_open:
        import threading
        import webbrowser

        def _open_browser() -> None:
            import time

            time.sleep(1.0)
            webbrowser.open(f"http://{host}:{port}")

        threading.Thread(target=_open_browser, daemon=True).start()

    uvicorn.run(app, host=host, port=port, log_level="warning")
