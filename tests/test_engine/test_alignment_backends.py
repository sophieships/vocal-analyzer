"""Tests for picking an alignment backend by name."""

from __future__ import annotations

from pathlib import Path

import pytest

from vocal_analyzer.engine.alignment import AlignmentUnavailableError
from vocal_analyzer.engine.alignment_backends import align_transcript, get_alignment_backend
from vocal_analyzer.models.transcription import TranscriptResult, TranscriptSegment


def _transcript() -> TranscriptResult:
    return TranscriptResult(
        full_text="sip zoo",
        segments=[
            TranscriptSegment(text="sip", start=0.1, end=0.4),
            TranscriptSegment(text="zoo", start=0.5, end=0.9),
        ],
        model_name="tiny",
        vowel_formants=[],
    )


def test_transcript_alignment_backend_returns_existing_segments() -> None:
    transcript = _transcript()

    result = align_transcript(Path("sample.wav"), transcript, backend="transcript", language="en")

    assert result.backend_name == "transcript"
    assert result.language == "en"
    assert list(result.word_segments) == transcript.segments
    assert result.metadata == {
        "source": "transcript_segments",
        "transcript_model": "tiny",
    }
    with pytest.raises(TypeError):
        result.metadata["source"] = "mutated"  # type: ignore[index]


def test_get_alignment_backend_requires_mfa_config() -> None:
    with pytest.raises(AlignmentUnavailableError, match="MFA alignment requires"):
        get_alignment_backend("mfa")


def test_the_ctc_backend_refuses_a_transcript_that_has_no_pronunciations() -> None:
    # Without onnxruntime or the model files it is unavailable for that reason first.
    with pytest.raises(AlignmentUnavailableError):
        align_transcript(Path("sample.wav"), _transcript(), backend="ctc_wav2vec2", language="en")
