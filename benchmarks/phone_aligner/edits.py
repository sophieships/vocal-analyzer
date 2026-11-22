"""Transcript variants with one wrong, missing or extra word, to test robustness to a bad edit,
and one with a word outside the dictionary.

The edited word sits at one position per utterance, chosen from a hash of the utterance id so
every candidate sees the same edits. The replacement and inserted word is the first of
``REPLACEMENTS`` that differs from the word it replaces; all are in CMUdict. The ``unknown``
variant keeps the clean words, and the lexicon step gives the word at the edit no phones.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

REPLACEMENTS = ("garden", "yellow", "basket", "window")
KINDS = ("clean", "substitute", "delete", "insert", "unknown")


@dataclass(frozen=True)
class TranscriptVariant:
    """``reference_index[i]`` is the reference word transcript word ``i`` stands for (None for a
    word the edit put in); ``edit_at`` is the reference word index at the edit."""

    kind: str
    words: tuple[str, ...]
    reference_index: tuple[int | None, ...]
    edit_at: int | None = None


def variants(utterance_id: str, words: tuple[str, ...]) -> list[TranscriptVariant]:
    """The clean transcript and, for four words or more, its four single-word edits."""
    indices: tuple[int | None, ...] = tuple(range(len(words)))
    clean = TranscriptVariant("clean", words, indices)
    if len(words) < 4:
        return [clean]
    at = 1 + int(hashlib.sha256(utterance_id.encode()).hexdigest(), 16) % (len(words) - 2)
    other = next(word for word in REPLACEMENTS if word != words[at])
    return [
        clean,
        TranscriptVariant(
            "substitute",
            (*words[:at], other, *words[at + 1 :]),
            (*indices[:at], None, *indices[at + 1 :]),
            at,
        ),
        TranscriptVariant(
            "delete", (*words[:at], *words[at + 1 :]), (*indices[:at], *indices[at + 1 :]), at
        ),
        TranscriptVariant(
            "insert", (*words[:at], other, *words[at:]), (*indices[:at], None, *indices[at:]), at
        ),
        TranscriptVariant("unknown", words, indices, at),
    ]
