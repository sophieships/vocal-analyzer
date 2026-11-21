"""Tests for the alignment backend that reuses the transcript's own word timestamps."""

from __future__ import annotations

from pathlib import Path

import pytest

from vocal_analyzer.engine.alignment import (
    AlignmentRequest,
    AlignmentUnavailableError,
    TranscriptSegmentAlignmentBackend,
)
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def test_transcript_alignment_backend_requires_transcript() -> None:
    with pytest.raises(AlignmentUnavailableError, match="Transcript alignment"):
        TranscriptSegmentAlignmentBackend().align(
            AlignmentRequest(audio_path=Path("a.wav"), transcript=None)  # type: ignore[arg-type]
        )


def test_transcript_alignment_backend_returns_the_transcripts_timed_words() -> None:
    transcript = TranscriptResult(
        full_text="sip zoo",
        segments=[
            TranscriptSegment(text="sip", start=0.1, end=0.4),
            TranscriptSegment(text="zoo", start=0.5, end=0.9),
        ],
        model_name="tiny",
        vowel_formants=[],
    )

    result = TranscriptSegmentAlignmentBackend().align(
        AlignmentRequest(audio_path=Path("sample.wav"), transcript=transcript, language="en")
    )

    assert result.backend_name == "transcript"
    assert result.language == "en"
    assert [(s.text, s.start, s.end) for s in result.word_segments] == [
        ("sip", 0.1, 0.4),
        ("zoo", 0.5, 0.9),
    ]
    assert result.metadata == {"source": "transcript_segments", "transcript_model": "tiny"}
    with pytest.raises(TypeError):
        result.metadata["source"] = "mutated"  # type: ignore[index]
