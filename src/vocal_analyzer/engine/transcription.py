"""Whisper-based audio transcription with word-level timestamps.

The default backend is ``faster-whisper``; ``openai-whisper`` remains
available as a legacy backend selected via the ``backend`` kwarg or the
``VOCAL_WHISPER_BACKEND`` environment variable. Both backends return
the same :class:`TranscriptResult` shape.

Install the default backend with::

    uv sync --extra transcribe

Or the legacy openai-whisper backend with::

    uv sync --extra transcribe-openai
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final, Literal, get_args

from vocal_analyzer.engine._whisper_faster import transcribe_faster_whisper
from vocal_analyzer.engine._whisper_openai import transcribe_openai_whisper
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult

__all__ = [
    "DEFAULT_BACKEND",
    "DEFAULT_MODEL",
    "SUPPORTED_BACKENDS",
    "SUPPORTED_MODELS",
    "TranscriptionBackend",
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

TranscriptionBackend = Literal["openai-whisper", "faster-whisper"]
SUPPORTED_BACKENDS: Final[tuple[TranscriptionBackend, ...]] = get_args(TranscriptionBackend)
DEFAULT_BACKEND: Final[TranscriptionBackend] = "faster-whisper"

_BACKEND_ENV_VAR = "VOCAL_WHISPER_BACKEND"


def _resolve_backend(backend: str | None) -> TranscriptionBackend:
    """Pick the backend explicitly, from the env var, or fall back to default."""
    if backend is None:
        backend = os.environ.get(_BACKEND_ENV_VAR) or DEFAULT_BACKEND
    if backend not in SUPPORTED_BACKENDS:
        raise ValueError(
            f"Unsupported transcription backend '{backend}'. "
            f"Choose from: {', '.join(SUPPORTED_BACKENDS)}"
        )
    return backend  # type: ignore[return-value]


def transcribe_audio(
    audio_path: Path,
    model_name: str = DEFAULT_MODEL,
    backend: str | None = None,
) -> TranscriptResult:
    """Transcribe an audio file and return word-level segments.

    Args:
        audio_path: Path to the audio file (WAV, MP3, etc.).
        model_name: Whisper model size. One of: tiny, base, small, medium.
            The ``base`` model (74M params) is recommended — it provides
            accurate word-level timestamps for clear speech recordings
            while keeping download size reasonable (~150 MB).
        backend: ``"faster-whisper"`` (default) or ``"openai-whisper"``.
            When ``None``, honors the ``VOCAL_WHISPER_BACKEND`` environment
            variable and otherwise defaults to ``faster-whisper``.
    """
    if model_name not in SUPPORTED_MODELS:
        raise ValueError(
            f"Unsupported model '{model_name}'. Choose from: {', '.join(SUPPORTED_MODELS)}"
        )

    resolved = _resolve_backend(backend)
    if resolved == "openai-whisper":
        return transcribe_openai_whisper(audio_path, model_name)
    return transcribe_faster_whisper(audio_path, model_name)
