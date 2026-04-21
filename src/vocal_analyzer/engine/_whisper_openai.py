"""openai-whisper backend implementation.

Requires the optional ``openai-whisper`` package::

    uv sync --extra transcribe-openai

This module is a private implementation detail of
``vocal_analyzer.engine.transcription``; callers should always go
through :func:`transcribe_audio` which dispatches to the selected
backend.
"""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.engine.transcription_errors import (
    TranscriptionPayloadError,
    WhisperNotAvailableError,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def _require_whisper():
    """Import and return the whisper module, raising a clear error if missing."""
    try:
        import whisper  # type: ignore[import-untyped]

        return whisper
    except ImportError as e:
        raise WhisperNotAvailableError(
            "openai-whisper is not installed. Install it with:\n"
            "  uv sync --extra transcribe-openai"
        ) from e


def transcribe_openai_whisper(
    audio_path: Path,
    model_name: str,
) -> TranscriptResult:
    """Transcribe ``audio_path`` with openai-whisper at word granularity."""
    whisper = _require_whisper()
    model = whisper.load_model(model_name)
    raw = model.transcribe(str(audio_path), word_timestamps=True)

    segments: list[TranscriptSegment] = []
    for seg in raw.get("segments", []):
        for word_info in seg.get("words", []):
            try:
                text = word_info["word"]
                start = word_info["start"]
                end = word_info["end"]
            except KeyError as missing:
                raise TranscriptionPayloadError(
                    f"Whisper word payload is missing required key {missing}; "
                    f"got keys {sorted(word_info.keys())}. This usually means "
                    "the openai-whisper version installed does not return "
                    "word-level timestamps in the expected format."
                ) from missing
            segments.append(
                TranscriptSegment(
                    text=text.strip(),
                    start=round(start, 3),
                    end=round(end, 3),
                )
            )

    full_text = raw.get("text", "").strip()

    return TranscriptResult(
        full_text=full_text,
        segments=segments,
        model_name=model_name,
        vowel_formants=[],
    )
