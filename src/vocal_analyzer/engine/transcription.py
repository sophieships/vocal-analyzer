"""Whisper-based audio transcription with word-level timestamps.

Install with::

    make sync
"""

from __future__ import annotations

import importlib.util
import platform
from pathlib import Path
from typing import Final, Literal, get_args

from vocal_analyzer.engine._whisper_faster import transcribe_faster_whisper
from vocal_analyzer.engine._whisper_mlx import transcribe_mlx_whisper
from vocal_analyzer.engine.alignment import DEFAULT_ALIGNMENT_LANGUAGE
from vocal_analyzer.engine.install_hints import TRANSCRIPTION_INSTALL_HINT
from vocal_analyzer.engine.transcript_cleanup import whisper_language
from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.engine.whisper_models import ResolvedWhisperBackendName
from vocal_analyzer.models.transcription import TranscriptResult, check_word_intervals

__all__ = [
    "DEFAULT_BACKEND",
    "DEFAULT_MODEL",
    "SUPPORTED_BACKENDS",
    "SUPPORTED_MODELS",
    "TranscriptionPayloadError",
    "WhisperBackendName",
    "WhisperModelName",
    "WhisperNotAvailableError",
    "resolve_whisper_backend",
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

WhisperBackendName = Literal["auto", "faster-whisper", "mlx"]
SUPPORTED_BACKENDS: Final[tuple[WhisperBackendName, ...]] = get_args(WhisperBackendName)
DEFAULT_BACKEND: Final[WhisperBackendName] = "auto"


def _is_macos_arm64() -> bool:
    return platform.system() == "Darwin" and platform.machine() == "arm64"


def _is_mlx_whisper_installed() -> bool:
    return importlib.util.find_spec("mlx_whisper") is not None


def resolve_whisper_backend(
    backend: str = DEFAULT_BACKEND,
) -> ResolvedWhisperBackendName:
    """Resolve an operator-facing backend name into a concrete implementation.

    ``auto`` prefers MLX only when this is an Apple Silicon host and the
    optional package is importable. Otherwise it falls back to the existing
    faster-whisper CPU backend.
    """
    if backend not in SUPPORTED_BACKENDS:
        raise ValueError(
            f"Unsupported Whisper backend '{backend}'. Choose from: {', '.join(SUPPORTED_BACKENDS)}"
        )

    if backend == "auto":
        return "mlx" if _is_macos_arm64() and _is_mlx_whisper_installed() else "faster-whisper"

    if backend == "mlx":
        if not _is_macos_arm64():
            raise WhisperNotAvailableError(
                "mlx-whisper is only supported on macOS arm64 Apple Silicon hosts."
            )
        if not _is_mlx_whisper_installed():
            raise WhisperNotAvailableError(
                f"mlx-whisper is not installed. {TRANSCRIPTION_INSTALL_HINT}"
            )
        return "mlx"

    return "faster-whisper"


def transcribe_audio(
    audio_path: Path,
    model_name: str = DEFAULT_MODEL,
    *,
    backend: str = DEFAULT_BACKEND,
    language: str | None = DEFAULT_ALIGNMENT_LANGUAGE,
) -> TranscriptResult:
    """Transcribe an audio file and return word-level segments.

    Args:
        audio_path: Path to the audio file (WAV, MP3, etc.).
        model_name: Whisper model size. One of: tiny, base, small, medium.
            The ``base`` model (74M params) is recommended — it provides
            accurate word-level timestamps for clear speech recordings
            while keeping download size reasonable (~150 MB).
        language: The analysis language tag (``alignment_language``), e.g. ``en``;
            None lets Whisper detect the language.

    Raises TranscriptionPayloadError when a backend's words are not recording-relative
    intervals (``check_word_intervals``).
    """
    if model_name not in SUPPORTED_MODELS:
        raise ValueError(
            f"Unsupported model '{model_name}'. Choose from: {', '.join(SUPPORTED_MODELS)}"
        )

    resolved_backend = resolve_whisper_backend(backend)
    code = whisper_language(language)
    if resolved_backend == "mlx":
        result = transcribe_mlx_whisper(audio_path, model_name, language=code)
    else:
        result = transcribe_faster_whisper(audio_path, model_name, language=code)
    try:
        check_word_intervals(result.segments)
    except ValueError as error:
        raise TranscriptionPayloadError(f"{resolved_backend} returned {error}") from error
    return result
