"""faster-whisper backend (stub pending implementation in the next commit)."""

from __future__ import annotations

from pathlib import Path

from vocal_analyzer.models.transcription import TranscriptResult


def transcribe_faster_whisper(
    audio_path: Path,
    model_name: str,
) -> TranscriptResult:
    raise NotImplementedError("faster-whisper backend is not yet implemented")
