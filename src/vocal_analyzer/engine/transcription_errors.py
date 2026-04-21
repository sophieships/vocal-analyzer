"""Shared exception types for transcription backends."""

from __future__ import annotations


class WhisperNotAvailableError(Exception):
    """Raised when the selected transcription backend is not installed."""


class TranscriptionPayloadError(Exception):
    """Raised when a backend returns a word payload missing required timing keys.

    Each backend has its own word-payload contract (openai-whisper returns
    ``{"word", "start", "end"}`` dicts; faster-whisper returns ``Word``
    objects with ``.word``/``.start``/``.end``). When those contracts are
    violated — e.g. a model that omits word timestamps, or a short
    utterance where faster-whisper leaves ``start``/``end`` as ``None`` —
    we surface a precise error rather than letting an attribute/key error
    bubble out of the enumeration loop.
    """
