"""Fixed Burg ceiling shared by analysis and transcription."""

from typing import Annotated

import typer

from vocal_analyzer.engine.constants import FORMANT_CEILING_MAX_HZ, FORMANT_CEILING_MIN_HZ


def _ceiling(value: float | None) -> float | None:
    if value is not None and not FORMANT_CEILING_MIN_HZ <= value <= FORMANT_CEILING_MAX_HZ:
        raise typer.BadParameter(
            f"Expected a ceiling from {FORMANT_CEILING_MIN_HZ} to {FORMANT_CEILING_MAX_HZ} Hz."
        )
    return value


MaxFormant = Annotated[
    float | None,
    typer.Option(
        callback=_ceiling,
        help="Maximum formant frequency in Hz. Omit for automatic ceiling search.",
    ),
]
