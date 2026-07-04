"""CLI entry point for vocal-analyzer."""

import typer

from vocal_analyzer.cli.analyze_cmd import analyze

app = typer.Typer(
    name="vocal-analyzer",
    help="Analyze voice recordings for descriptive acoustic tracking.",
    no_args_is_help=True,
)

app.command()(analyze)


# History and compare commands will be registered here once implemented.
# They are in a separate module to keep imports clean.
def _register_history_commands() -> None:
    from vocal_analyzer.cli.history_cmd import compare, history

    app.command()(history)
    app.command()(compare)


_register_history_commands()


def _register_transcribe_command() -> None:
    from vocal_analyzer.cli.transcribe_cmd import transcribe

    app.command()(transcribe)


_register_transcribe_command()


def _register_serve_command() -> None:
    from vocal_analyzer.cli.serve_cmd import serve

    app.command()(serve)


_register_serve_command()


def _register_config_command() -> None:
    from vocal_analyzer.cli.config_cmd import config_app

    app.add_typer(config_app, name="config")


_register_config_command()


def _register_enrollment_commands() -> None:
    from vocal_analyzer.cli.enrollment_cmd import (
        enroll_reference,
        list_references,
    )

    app.command(name="enroll-reference")(enroll_reference)
    app.command(name="list-references")(list_references)


_register_enrollment_commands()


def _register_migrate_command() -> None:
    from vocal_analyzer.cli.migrate_cmd import migrate

    app.command(name="migrate")(migrate)


_register_migrate_command()


def _register_doctor_command() -> None:
    from vocal_analyzer.cli.doctor_cmd import doctor

    app.command()(doctor)


_register_doctor_command()


def _register_warm_whisper_command() -> None:
    from vocal_analyzer.cli.warm_cmd import warm_whisper

    app.command(name="warm-whisper")(warm_whisper)


_register_warm_whisper_command()
