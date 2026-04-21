"""Whisper-based audio transcription with word-level timestamps.

Install with::

    uv sync --extra transcribe
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Literal, get_args

from vocal_analyzer.engine._whisper_faster import transcribe_faster_whisper
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult

__all__ = [
    "DEFAULT_MODEL",
    "SUPPORTED_MODELS",
    "TranscriptionPayloadError",
    "WhisperModelName",
    "WhisperNotAvailableError",
    "transcribe_audio",
]

# `WhisperModelName` is the canonical closed set of supported Whisper model
# sizes. Typing this as a Literal gives mypy/Pyright compile-time narrowing
# wherever a model name is passed around — a value like `"enormous"` would
# be a static type error at the call site instead of surfacing only at the
# runtime validation boundary inside config.save_config.
WhisperModelName = Literal["tiny", "base", "small", "medium"]

# Derive the runtime tuple from the Literal so the two can never drift.
# When a new Whisper size ships upstream, update `WhisperModelName` and
# this tuple is updated automatically.
SUPPORTED_MODELS: Final[tuple[WhisperModelName, ...]] = get_args(WhisperModelName)
DEFAULT_MODEL: Final[WhisperModelName] = "small"


def transcribe_audio(
    audio_path: Path,
    model_name: str = DEFAULT_MODEL,
) -> TranscriptResult:
    """Transcribe an audio file and return word-level segments.

    Args:
        audio_path: Path to the audio file (WAV, MP3, etc.).
        model_name: Whisper model size. One of: tiny, base, small, medium.
            The ``base`` model (74M params) is recommended — it provides
            accurate word-level timestamps for clear speech recordings
            while keeping download size reasonable (~150 MB).
    """
    if model_name not in SUPPORTED_MODELS:
        raise ValueError(
            f"Unsupported model '{model_name}'. Choose from: {', '.join(SUPPORTED_MODELS)}"
        )

    return transcribe_faster_whisper(audio_path, model_name)
