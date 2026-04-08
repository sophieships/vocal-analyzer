"""Whisper-based audio transcription with word-level timestamps.

Requires the optional ``openai-whisper`` package::

    pip install vocal-analyzer[transcribe]
"""

from __future__ import annotations

from pathlib import Path
from typing import Final, Literal, get_args

from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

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
DEFAULT_MODEL: Final[WhisperModelName] = "base"


class WhisperNotAvailableError(Exception):
    """Raised when the openai-whisper package is not installed."""


def _require_whisper():
    """Import and return the whisper module, raising a clear error if missing."""
    try:
        import whisper  # type: ignore[import-untyped]

        return whisper
    except ImportError as e:
        raise WhisperNotAvailableError(
            "Whisper is not installed. Install it with:\n"
            "  pip install vocal-analyzer[transcribe]"
        ) from e


def transcribe_audio(
    audio_path: Path,
    model_name: str = DEFAULT_MODEL,
) -> TranscriptResult:
    """Transcribe an audio file using Whisper and return word-level segments.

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

    whisper = _require_whisper()
    model = whisper.load_model(model_name)
    raw = model.transcribe(str(audio_path), word_timestamps=True)

    segments: list[TranscriptSegment] = []
    for seg in raw.get("segments", []):
        for word_info in seg.get("words", []):
            segments.append(
                TranscriptSegment(
                    text=word_info["word"].strip(),
                    start=round(word_info["start"], 3),
                    end=round(word_info["end"], 3),
                )
            )

    full_text = raw.get("text", "").strip()

    return TranscriptResult(
        full_text=full_text,
        segments=segments,
        model_name=model_name,
        vowel_formants=[],
    )
