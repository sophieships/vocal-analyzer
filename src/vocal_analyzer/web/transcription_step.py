"""Transcription ahead of a web analysis, and the status the report shows for it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.models.transcription import TranscriptResult

logger = logging.getLogger(__name__)

# Top-level module names considered "optional transcription dependencies".
# An ImportError inside the transcription try-block is re-classified as
# "unavailable" (with an install hint) only if the failing module is in
# this set. Any other ImportError — notably first-party module failures
# (vocal_analyzer.engine.vowel_formants, models.timeline) — falls through
# to the generic error handler so a refactor breakage can't be disguised
# as a missing install.
_OPTIONAL_TRANSCRIPTION_MODULES: frozenset[str] = frozenset(
    {
        "faster_whisper",
        "ctranslate2",
        "mlx",
        "mlx_whisper",
        "onnxruntime",
    }
)


def transcribe_for_analysis(
    audio_path: Path,
    *,
    job_id: str,
    model: str,
    backend: str,
    language: str,
    sibilant_method: str,
    begin: Callable[[], bool],
) -> tuple[TranscriptResult | None, dict[str, Any]] | None:
    """Transcribe before analysis; return the transcript and its report status.

    ``begin`` records the transcribing phase and returns False when the job was
    fenced, in which case this returns None and the caller stops.
    """
    try:
        if not begin():
            return None
        from vocal_analyzer.engine.transcription import (
            WhisperNotAvailableError,
            transcribe_audio,
        )

        transcript = transcribe_audio(
            audio_path,
            model_name=model,
            backend=backend,
            language=language,
        )
        return transcript, {
            "state": "available",
            "model": model,
            "requested_backend": backend,
            "backend": getattr(transcript, "backend_name", None) or backend,
        }
    except WhisperNotAvailableError:
        logger.info("Skipping transcription because Whisper is unavailable.")
        if sibilant_method == "word_gated":
            message = (
                "Transcription unavailable, so the word-gated sibilant "
                f"analysis cannot run. {TRANSCRIPTION_INSTALL_HINT}"
            )
        else:
            message = "Transcription unavailable for this recording."
        return None, {"state": "unavailable", "message": message}
    except ImportError as exc:
        failed_module = (exc.name or "").split(".", 1)[0]
        if failed_module in _OPTIONAL_TRANSCRIPTION_MODULES:
            logger.exception(
                "Skipping transcription because optional dependency %r "
                "could not be imported (job %s).",
                failed_module,
                job_id,
            )
            if sibilant_method == "word_gated":
                message = (
                    "Transcription unavailable, so the word-gated sibilant "
                    "analysis cannot run. An optional dependency could "
                    f"not be imported. {TRANSCRIPTION_INSTALL_HINT}"
                )
            else:
                message = (
                    "Transcription unavailable: an optional dependency "
                    f"could not be imported. {TRANSCRIPTION_INSTALL_HINT}"
                )
            return None, {"state": "unavailable", "message": message}
        logger.exception(
            "Transcription failed during web analysis for job %s "
            "due to non-optional ImportError (module=%r).",
            job_id,
            failed_module,
        )
        return None, {
            "state": "error",
            "message": "Transcription failed, so these results do not include transcript data.",
        }
    except Exception:
        logger.exception("Transcription failed during web analysis for job %s.", job_id)
        return None, {
            "state": "error",
            "message": "Transcription failed, so these results do not include transcript data.",
        }
