"""Pick an alignment backend by name and align a transcript with it."""

from __future__ import annotations

from pathlib import Path
from typing import assert_never

from vocal_analyzer.engine.alignment import (
    AlignmentBackend,
    AlignmentBackendName,
    AlignmentRequest,
    AlignmentResult,
    AlignmentUnavailableError,
    MontrealForcedAlignerBackend,
    MontrealForcedAlignerConfig,
    TranscriptSegmentAlignmentBackend,
)
from vocal_analyzer.engine.ctc_alignment import CtcWav2Vec2AlignmentBackend
from vocal_analyzer.models.transcription import TranscriptResult


def align_transcript(
    audio_path: Path,
    transcript: TranscriptResult,
    *,
    backend: AlignmentBackendName = "transcript",
    language: str | None = None,
    mfa_config: MontrealForcedAlignerConfig | None = None,
) -> AlignmentResult:
    """Align ``transcript`` to ``audio_path`` with a selected backend."""
    request = AlignmentRequest(
        audio_path=audio_path,
        transcript=transcript,
        language=language,
    )
    return get_alignment_backend(backend, mfa_config=mfa_config).align(request)


def get_alignment_backend(
    backend: AlignmentBackendName,
    *,
    mfa_config: MontrealForcedAlignerConfig | None = None,
) -> AlignmentBackend:
    """Return a configured alignment backend by name."""
    if backend == "transcript":
        return TranscriptSegmentAlignmentBackend()
    if backend == "mfa":
        if mfa_config is None:
            raise AlignmentUnavailableError("MFA alignment requires MontrealForcedAlignerConfig.")
        return MontrealForcedAlignerBackend(mfa_config)
    if backend == "ctc_wav2vec2":
        return CtcWav2Vec2AlignmentBackend()
    assert_never(backend)
