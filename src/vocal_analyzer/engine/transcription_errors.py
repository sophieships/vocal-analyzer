"""Exception types for the transcription pipeline."""

from __future__ import annotations


class WhisperNotAvailableError(Exception):
    """Raised when faster-whisper is not installed."""


class TranscriptionPayloadError(Exception):
    """Raised when faster-whisper returns a word payload missing required timing.

    faster-whisper yields ``Word`` objects with ``.word``/``.start``/``.end``.
    When that contract is violated — e.g. a model that omits word
    timestamps, or a short utterance where ``start``/``end`` come back as
    ``None`` — we surface a precise error rather than letting an attribute
    error bubble out of the enumeration loop.
    """
