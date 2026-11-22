"""The phone-interval shape every candidate returns: ``AlignmentBackend`` extended to phones.

A candidate has the production backend's ``name``, ``is_available()`` and ``align(request)``.
The request adds the pronunciation of each word, chosen once outside the aligner so every backend
labels its vowels from the same text; the result adds per-phone word index and confidence. The
production form is ``AlignmentRequest.pronunciations`` and the ``word_index`` and ``confidence``
fields of ``PhoneSegment``; ``ctc.py`` adapts the engine backend to this shape.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from vocal_analyzer.models.transcription import TranscriptSegment


@dataclass(frozen=True)
class PhoneAlignmentRequest:
    audio_path: Path
    words: tuple[str, ...]
    pronunciations: tuple[tuple[str, ...], ...]
    language: str = "en"


@dataclass(frozen=True)
class AlignedPhone:
    """One dictionary phone (ARPAbet with stress) placed in time.

    ``confidence`` is the backend's own 0..1 score for the phone (CTC: mean posterior over its
    frames; Whisper: the word's token probability), or None.
    """

    label: str
    start: float
    end: float
    word_index: int
    confidence: float | None = None


@dataclass(frozen=True)
class PhoneAlignment:
    backend_name: str
    word_segments: tuple[TranscriptSegment, ...]
    phones: tuple[AlignedPhone, ...]
    metadata: dict[str, str] = field(default_factory=dict)


class PhoneAligner(Protocol):
    """``load`` downloads and opens the model; ``model_bytes`` is then its size on disk."""

    name: str
    model_bytes: int

    def is_available(self) -> bool: ...

    def load(self) -> None: ...

    def align(self, request: PhoneAlignmentRequest) -> PhoneAlignment: ...


def proportional_phones(
    words: Sequence[TranscriptSegment],
    pronunciations: Sequence[tuple[str, ...]],
    confidences: Sequence[float | None] | None = None,
) -> tuple[AlignedPhone, ...]:
    """Split each word's interval into equal shares, one per dictionary phone, in order.

    This is how a word-timing method yields phone intervals: Whisper's timing, and the floor
    row built from the reference word timing.
    """
    phones = []
    for index, (word, phones_of_word) in enumerate(zip(words, pronunciations, strict=True)):
        if not phones_of_word:
            continue
        share = (word.end - word.start) / len(phones_of_word)
        for position, label in enumerate(phones_of_word):
            phones.append(
                AlignedPhone(
                    label=label,
                    start=round(word.start + position * share, 4),
                    end=round(word.start + (position + 1) * share, 4),
                    word_index=index,
                    confidence=None if confidences is None else confidences[index],
                )
            )
    return tuple(phones)
