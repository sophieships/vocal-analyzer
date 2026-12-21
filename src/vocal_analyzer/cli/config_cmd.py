"""The 'config' CLI command group — show/set persistent user preferences."""

from __future__ import annotations

import typer

from vocal_analyzer import config as config_file
from vocal_analyzer.cli.display import console
from vocal_analyzer.config import (
    load_config,
    update_errored_job_retention_days,
    update_goal_profile,
    update_show_classification,
    update_whisper_backend,
    update_whisper_model,
)
from vocal_analyzer.engine.transcription import SUPPORTED_BACKENDS, SUPPORTED_MODELS
from vocal_analyzer.models.profiles import (
    builtin_goal_profiles,
    validate_goal_profile_key,
)

config_app = typer.Typer(
    name="config",
    help="Show or update persistent vocal-analyzer preferences.",
    no_args_is_help=True,
)

set_app = typer.Typer(
    name="set",
    help="Update a single config field.",
    no_args_is_help=True,
)
config_app.add_typer(set_app, name="set")


@config_app.command("show")
def show() -> None:
    """Print the effective user config (resolved from file or defaults)."""
    config_path = config_file.get_config_path()
    config = load_config(config_path)

    console.print(f"[dim]Config file:[/dim] {config_path}")
    if not config_path.exists():
        console.print("[dim](file does not exist yet — showing built-in defaults)[/dim]")
    console.print(f"whisper_model = [bold]{config.whisper_model}[/bold]")
    console.print(f"whisper_backend = [bold]{config.whisper_backend}[/bold]")
    console.print(f"goal_profile  = [bold]{config.goal_profile}[/bold]")
    console.print(f"show_classification = [bold]{str(config.show_classification).lower()}[/bold]")
    console.print(f"errored_job_retention_days = [bold]{config.errored_job_retention_days}[/bold]")
    console.print(f"pitch_floor = [bold]{config.pitch_floor:g}[/bold]")
    console.print(f"pitch_ceiling = [bold]{config.pitch_ceiling:g}[/bold]")
    console.print(f"formant_mode = [bold]{config.formant_mode}[/bold]")
    console.print(f"sibilant_method = [bold]{config.sibilant_method}[/bold]")


@set_app.command("whisper-model")
def set_whisper_model(
    value: str = typer.Argument(
        ...,
        help=f"Whisper model size. One of: {', '.join(SUPPORTED_MODELS)}.",
    ),
) -> None:
    """Persist a new default Whisper model to the user config file."""
    if value not in SUPPORTED_MODELS:
        console.print(
            f"[red]Error:[/red] Unsupported model {value!r}. "
            f"Choose from: {', '.join(SUPPORTED_MODELS)}"
        )
        raise typer.Exit(1)

    config_path = config_file.get_config_path()
    update_whisper_model(value, config_path)
    console.print(f"[green]Saved[/green] whisper_model = [bold]{value}[/bold] to {config_path}")


@set_app.command("whisper-backend")
def set_whisper_backend(
    value: str = typer.Argument(
        ...,
        help=f"Whisper backend. One of: {', '.join(SUPPORTED_BACKENDS)}.",
    ),
) -> None:
    """Persist a new default Whisper backend to the user config file."""
    if value not in SUPPORTED_BACKENDS:
        console.print(
            f"[red]Error:[/red] Unsupported backend {value!r}. "
            f"Choose from: {', '.join(SUPPORTED_BACKENDS)}"
        )
        raise typer.Exit(1)

    config_path = config_file.get_config_path()
    update_whisper_backend(value, config_path)
    console.print(f"[green]Saved[/green] whisper_backend = [bold]{value}[/bold] to {config_path}")


@set_app.command("goal-profile")
def set_goal_profile(
    value: str = typer.Argument(
        ...,
        help=f"Voice goal profile. One of: {', '.join(sorted(builtin_goal_profiles()))}.",
    ),
) -> None:
    """Persist a new default voice goal profile to the user config file."""
    try:
        validate_goal_profile_key(value)
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc

    config_path = config_file.get_config_path()
    update_goal_profile(value, config_path)
    console.print(f"[green]Saved[/green] goal_profile = [bold]{value}[/bold] to {config_path}")


@set_app.command("show-classification")
def set_show_classification(
    value: bool = typer.Argument(
        ...,
        help=(
            "Whether to show reference-band (gender-coding) classification. "
            "Turning it off keeps every metric value but drops the "
            "masculine/androgynous/feminine labels and bands."
        ),
    ),
) -> None:
    """Persist the reference-band classification toggle to the user config file."""
    config_path = config_file.get_config_path()
    update_show_classification(value, config_path)
    console.print(
        f"[green]Saved[/green] show_classification = "
        f"[bold]{str(value).lower()}[/bold] to {config_path}"
    )


@set_app.command("errored-job-retention-days")
def set_errored_job_retention_days(
    value: int = typer.Argument(
        ...,
        help=(
            "Days a failed analysis (and its audio) is kept before the web "
            "retention sweep reclaims it. 0 disables the sweep."
        ),
    ),
) -> None:
    """Persist the errored-analysis retention window to the user config file."""
    try:
        update_errored_job_retention_days(value, config_file.get_config_path())
    except ValueError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(1) from exc
    console.print(
        f"[green]Saved[/green] errored_job_retention_days = "
        f"[bold]{value}[/bold] to {config_file.get_config_path()}"
    )
