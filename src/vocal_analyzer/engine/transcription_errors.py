"""Exception types for the transcription pipeline."""

from __future__ import annotations


class WhisperNotAvailableError(Exception):
    """Raised when a requested Whisper backend is not available."""


class TranscriptionPayloadError(Exception):
    """Raised when Whisper returns a word payload missing required timing.

    The transcription backends must yield per-word text with start/end
    seconds. When that contract is violated — e.g. a model that omits word
    timestamps, or a short utterance where ``start``/``end`` come back as
    ``None`` — we surface a precise error rather than letting an attribute
    error bubble out of the enumeration loop.
    """
