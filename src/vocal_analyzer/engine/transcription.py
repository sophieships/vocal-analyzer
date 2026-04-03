"""Whisper-based audio transcription with word-level timestamps.

Requires the optional ``openai-whisper`` package::

    pip install vocal-analyzer[transcribe]
"""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment

SUPPORTED_MODELS = ("tiny", "base", "small", "medium")
DEFAULT_MODEL = "base"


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
