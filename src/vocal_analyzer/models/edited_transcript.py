"""A recording's edited transcript: the stored shape and the word diff that times the words.

The installed app and the browser version store one shape (``schema`` 1). ``whisper_words``
keeps the words Whisper gave, for "Show original", each with Whisper's ``probability`` (0..1)
when the report it came from stored one; ``words`` holds the person's words, each timed by
``time_edited_words`` and without a probability. A word of either list with ``joins_previous``
continues the word before it, as Whisper wrote it ("P" then ".D.,"); the person reads and types
the two as one word, "P.D.,". ``consumed_by`` names the re-analysis that
ran with the words, or is null. Edits are newer than that analysis when ``edited_at`` is later
than ``consumed_by.at``.

The timing rule: a word the person left as Whisper wrote it keeps Whisper's start and end and
``changed`` false, and a word they left as Whisper's joined words read keeps those words. A run
of changed words (replaced, inserted or deleted, found by a word-level diff of the texts) takes
the time span of the Whisper words it replaces, and its words share that span in proportion to
their character counts, with ``changed`` true. A run that replaces no Whisper word (an
insertion) is placed by the words' hints (``PlacedWord``): consecutive words with the same hint
share that span by character count, a word without a hint joining the group before it (or the
first group), and each span is clamped to the gap between the Whisper words on either side of
the insertion. An insertion with no hints takes a zero-length span at the end of the word before
it, or at the start of the first word when it opens the recording. Words the diff matches ignore
their hints for timing. When every word has a hint (the reading sends its row's span on each),
the diff pairs a word only with a Whisper word in that row's reach, from the middle of the gap
before the row to the middle of the gap after it, so a phrase said several times keeps each
saying's times. Forced alignment (#1236) will replace this rule.

A save (``apply_transcript_edit``) times the person's words against the Whisper words of the
recording's stored edit, or else of its report (the client never sends them), and keeps the
stored edit's ``consumed_by``. This module is in the browser runtime's bundle, so the installed
route and the browser worker both save edits with this code.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from difflib import SequenceMatcher
from itertools import pairwise
from typing import Any, Literal

from vocal_analyzer.models.transcription import (
    TranscriptResult,
    TranscriptSegment,
    WordProbability,
    joined_text,
)

EDITED_TRANSCRIPT_SCHEMA: Literal[1] = 1
#: ``TranscriptResult.model_name`` of a transcript built from the person's words.
EDITED_MODEL_NAME = "edited"
# Interior word boundaries of a changed run are rounded to the millisecond.
_BOUNDARY_DECIMALS = 3


@dataclass(frozen=True)
class TimedWord:
    """One word and its time span in seconds."""

    text: str
    start: float
    end: float


@dataclass(frozen=True)
class WhisperTimedWord(TimedWord):
    """One word Whisper gave; ``probability`` is Whisper's, or None when the report had none,
    and ``joins_previous`` is the report's (``TranscriptSegment``)."""

    probability: WordProbability | None = None
    joins_previous: bool = False


@dataclass(frozen=True)
class PlacedWord:
    """One of the person's words as they typed it, with an optional placement hint: the span
    in seconds of the row they typed it into. Only an inserted word reads the hint."""

    text: str
    start: float | None = None
    end: float | None = None

    @property
    def hint(self) -> tuple[float, float] | None:
        return None if self.start is None or self.end is None else (self.start, self.end)


@dataclass(frozen=True)
class EditedWord(TimedWord):
    """One of the person's words; ``changed`` is true when Whisper did not write it there, and
    ``joins_previous`` when it is a Whisper word kept as written that joins the word before it."""

    changed: bool
    joins_previous: bool = False


@dataclass(frozen=True)
class _Written(TimedWord):
    """A word as the person reads and types it: one Whisper word and the words that join it."""

    parts: tuple[WhisperTimedWord, ...]


@dataclass(frozen=True)
class TranscriptConsumer:
    """The re-analysis that ran with the edited words: its method version, job and the time
    it took the words (ISO 8601 UTC)."""

    method_version: str
    job_id: str
    at: str


@dataclass(frozen=True)
class EditedTranscript:
    """The stored edited transcript of one recording (see the module docstring)."""

    edited_at: str
    whisper_words: tuple[WhisperTimedWord, ...]
    words: tuple[EditedWord, ...]
    consumed_by: TranscriptConsumer | None = None
    schema: Literal[1] = EDITED_TRANSCRIPT_SCHEMA

    @property
    def changed_word_count(self) -> int:
        """How many of the person's words Whisper did not write there."""
        return sum(word.changed for word in self.words)

    def consumed(self, consumer: TranscriptConsumer) -> EditedTranscript:
        """This transcript marked as used by ``consumer``."""
        return replace(self, consumed_by=consumer)

    def transcript_result(self) -> TranscriptResult:
        """The person's words as the transcript an analysis takes in place of Whisper's."""
        segments = [
            TranscriptSegment(word.text, word.start, word.end, joins_previous=word.joins_previous)
            for word in self.words
        ]
        return TranscriptResult(
            full_text=joined_text(segments),
            segments=segments,
            model_name=EDITED_MODEL_NAME,
            vowel_formants=[],
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "edited_at": self.edited_at,
            "whisper_words": [_whisper_dict(word) for word in self.whisper_words],
            "words": [_edited_dict(word) for word in self.words],
            "consumed_by": None
            if self.consumed_by is None
            else {
                "method_version": self.consumed_by.method_version,
                "job_id": self.consumed_by.job_id,
                "at": self.consumed_by.at,
            },
        }

    @classmethod
    def from_dict(cls, data: object) -> EditedTranscript:
        """Read a stored edited transcript; raises ``ValueError`` when it is malformed."""
        if not isinstance(data, Mapping) or data.get("schema") != EDITED_TRANSCRIPT_SCHEMA:
            raise ValueError("edited transcript must be an object with schema 1")
        consumer = data.get("consumed_by")
        if consumer is not None:
            if not isinstance(consumer, Mapping):
                raise ValueError("edited transcript consumed_by must be an object or null")
            consumer = TranscriptConsumer(
                method_version=_text(consumer.get("method_version"), "consumed_by.method_version"),
                job_id=_text(consumer.get("job_id"), "consumed_by.job_id"),
                at=_text(consumer.get("at"), "consumed_by.at"),
            )
        words = []
        for item in _items(data.get("words"), "words"):
            if not isinstance(item.get("changed"), bool):
                raise ValueError("edited transcript words need a boolean changed")
            word = _timed(item, "words")
            words.append(
                EditedWord(word.text, word.start, word.end, item["changed"], _joins(item, "words"))
            )
        return cls(
            edited_at=_text(data.get("edited_at"), "edited_at"),
            whisper_words=tuple(
                _whisper_word(item) for item in _items(data.get("whisper_words"), "whisper_words")
            ),
            words=tuple(words),
            consumed_by=consumer,
        )


def time_edited_words(
    whisper_words: Sequence[WhisperTimedWord], typed: Sequence[str | PlacedWord]
) -> tuple[EditedWord, ...]:
    """Time the person's words ``typed`` against ``whisper_words`` (the module's rule); a plain
    string is a word without a hint.

    Whisper's texts are compared without their surrounding whitespace, a word and the words
    that join it as one text. Raises ``ValueError``
    when a text is empty or holds whitespace, since each text is one word, or when a hint is
    not a pair of finite seconds with start <= end.
    """
    placed = [PlacedWord(word) if isinstance(word, str) else word for word in typed]
    for word in placed:
        if not word.text or any(character.isspace() for character in word.text):
            raise ValueError("each word must be non-empty text without spaces")
        if not _valid_hint(word):
            raise ValueError("a word's start and end must both be finite seconds, start <= end")
    texts = [word.text for word in placed]
    written = _written(whisper_words)
    matcher = SequenceMatcher(None, *_diff_keys(written, placed), autojunk=False)
    timed: list[EditedWord] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            timed.extend(
                EditedWord(part.text.strip(), part.start, part.end, False, k > 0)
                for word in written[i1:i2]
                for k, part in enumerate(word.parts)
            )
        elif i2 == i1 and any(word.hint for word in placed[j1:j2]):
            timed.extend(_placed(placed[j1:j2], _gap(written, i1)))
        elif j2 > j1:
            start, end = _replaced_span(written, i1, i2)
            timed.extend(_spread(texts[j1:j2], start, end))
    return tuple(timed)


def _written(whisper_words: Sequence[WhisperTimedWord]) -> list[_Written]:
    """Whisper's words as the person reads them: each word with the words that join it."""
    groups: list[list[WhisperTimedWord]] = []
    for word in whisper_words:
        if word.joins_previous and groups:
            groups[-1].append(word)
        else:
            groups.append([word])
    return [
        _Written(
            "".join(part.text.strip() for part in parts),
            parts[0].start,
            parts[-1].end,
            tuple(parts),
        )
        for parts in groups
    ]


def _diff_keys(
    whisper_words: Sequence[TimedWord], placed: Sequence[PlacedWord]
) -> tuple[list[Hashable], list[Hashable]]:
    """What the diff compares: the texts, each with its row when every typed word has a hint.

    Rows are the distinct hints in time order. A Whisper word belongs to the row whose reach
    holds its middle: from the middle of the gap before the row to the middle of the gap after.
    """
    whisper_texts: list[Hashable] = [word.text.strip() for word in whisper_words]
    texts: list[Hashable] = [word.text for word in placed]
    hints = [word.hint for word in placed if word.hint is not None]
    if not hints or len(hints) < len(placed):
        return whisper_texts, texts
    rows = sorted(set(hints))
    row_of = {hint: row for row, hint in enumerate(rows)}
    bounds = [(before[1] + after[0]) / 2 for before, after in pairwise(rows)]
    return (
        [
            (text, bisect_left(bounds, (word.start + word.end) / 2))
            for text, word in zip(whisper_texts, whisper_words, strict=True)
        ],
        [(text, row_of[hint]) for text, hint in zip(texts, hints, strict=True)],
    )


def edit_transcript(
    whisper_words: Sequence[WhisperTimedWord],
    typed: Sequence[str | PlacedWord],
    *,
    edited_at: str,
    consumed_by: TranscriptConsumer | None = None,
) -> EditedTranscript:
    """The edited transcript holding the person's words ``typed`` timed against
    ``whisper_words``."""
    return EditedTranscript(
        edited_at=edited_at,
        whisper_words=tuple(whisper_words),
        words=time_edited_words(whisper_words, typed),
        consumed_by=consumed_by,
    )


def utc_now() -> str:
    """The current time as ISO 8601 UTC, the format of ``edited_at`` and ``consumed_by.at``."""
    return datetime.now(UTC).isoformat()


def report_words(result: Mapping[str, Any] | None) -> tuple[WhisperTimedWord, ...]:
    """The words a report carries: its transcript's, or its timeline's aligned words, each
    with the ``probability`` and ``joins_previous`` the report stored for it (a timeline word
    has neither).

    The same choice as the reading's rows (``web/app/studio/transcript-rows-logic.ts``).
    """
    report = result or {}
    words = (report.get("transcript") or {}).get("segments") or (
        (report.get("timeline") or {}).get("word_segments") or []
    )
    return tuple(
        WhisperTimedWord(
            word["text"],
            float(word["start"]),
            float(word["end"]),
            _probability(word),
            word.get("joins_previous") is True,
        )
        for word in words
        if isinstance(word, dict)
        and isinstance(word.get("text"), str)
        and all(
            isinstance(word.get(key), int | float) and math.isfinite(word[key])
            for key in ("start", "end")
        )
    )


def apply_transcript_edit(
    previous: EditedTranscript | None,
    result: Mapping[str, Any] | None,
    typed: Sequence[PlacedWord],
    *,
    edited_at: str,
) -> EditedTranscript:
    """The edited transcript a recording stores when the person saves ``typed``.

    ``previous`` is the recording's stored edit and ``result`` its report. The words are timed
    against the Whisper words ``previous`` kept, or else the report's (``report_words``), and
    the edit keeps ``previous``'s ``consumed_by``, so the analysis that used earlier words stays
    named and the edits read as newer. Raises ``ValueError`` when there are no Whisper words and
    a word was not typed into a row (it cannot be timed), and as ``time_edited_words`` does.
    """
    whisper_words = previous.whisper_words if previous else report_words(result)
    if not whisper_words and not all(word.hint for word in typed):
        raise ValueError("This recording has no transcript to edit.")
    return edit_transcript(
        whisper_words,
        typed,
        edited_at=edited_at,
        consumed_by=previous.consumed_by if previous else None,
    )


def _replaced_span(words: Sequence[TimedWord], i1: int, i2: int) -> tuple[float, float]:
    if i2 > i1:
        return words[i1].start, words[i2 - 1].end
    if i1 > 0:
        return words[i1 - 1].end, words[i1 - 1].end
    if words:
        return words[0].start, words[0].start
    return 0.0, 0.0


def _valid_hint(word: PlacedWord) -> bool:
    if word.hint is None:
        return word.start is None and word.end is None
    start, end = word.hint
    return math.isfinite(start) and math.isfinite(end) and start <= end


def _gap(words: Sequence[TimedWord], i: int) -> tuple[float, float]:
    """The time between the Whisper words either side of an insertion before ``words[i]``."""
    return (
        words[i - 1].end if i > 0 else -math.inf,
        words[i].start if i < len(words) else math.inf,
    )


def _placed(run: Sequence[PlacedWord], gap: tuple[float, float]) -> list[EditedWord]:
    """An insertion run with hints: each group of words sharing a hint spreads over it."""
    groups: list[tuple[tuple[float, float], list[str]]] = []
    leading: list[str] = []
    for word in run:
        if word.hint is not None and (not groups or groups[-1][0] != word.hint):
            groups.append((word.hint, [*leading, word.text]))
            leading = []
        elif groups:
            groups[-1][1].append(word.text)
        else:
            leading.append(word.text)
    low, high = gap
    timed: list[EditedWord] = []
    for (start, end), texts in groups:
        start = min(max(start, low), high)
        timed.extend(_spread(texts, start, min(max(end, start), high)))
    return timed


def _spread(texts: Sequence[str], start: float, end: float) -> list[EditedWord]:
    total = sum(len(text) for text in texts)

    def boundary(characters: int) -> float:
        if characters == 0:
            return start
        if characters == total:
            return end
        at = round(start + (end - start) * characters / total, _BOUNDARY_DECIMALS)
        return min(max(at, start), end)

    words = []
    done = 0
    for text in texts:
        word_start = boundary(done)
        done += len(text)
        words.append(EditedWord(text, word_start, boundary(done), True))
    return words


def _timed_dict(word: TimedWord) -> dict[str, Any]:
    return {"text": word.text, "start": word.start, "end": word.end}


def _whisper_dict(word: WhisperTimedWord) -> dict[str, Any]:
    data = _timed_dict(word)
    if word.probability is not None:
        data["probability"] = word.probability
    if word.joins_previous:
        data["joins_previous"] = True
    return data


def _edited_dict(word: EditedWord) -> dict[str, Any]:
    data = {**_timed_dict(word), "changed": word.changed}
    if word.joins_previous:
        data["joins_previous"] = True
    return data


def _joins(item: Mapping[str, Any], field: str) -> bool:
    """A stored word's ``joins_previous``, false when absent."""
    value = item.get("joins_previous", False)
    if not isinstance(value, bool):
        raise ValueError(f"edited transcript {field} joins_previous must be a boolean")
    return value


def _probability(item: Mapping[str, Any]) -> float | None:
    """A word's stored probability; None when it is absent or not a number in 0..1."""
    value = item.get("probability")
    if isinstance(value, int | float) and not isinstance(value, bool) and 0 <= value <= 1:
        return float(value)
    return None


def _whisper_word(item: Mapping[str, Any]) -> WhisperTimedWord:
    word = _timed(item, "whisper_words")
    if item.get("probability") is not None and _probability(item) is None:
        raise ValueError("edited transcript whisper_words probability must be a number in 0..1")
    return WhisperTimedWord(
        word.text, word.start, word.end, _probability(item), _joins(item, "whisper_words")
    )


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"edited transcript {field} must be non-empty text")
    return value


def _items(value: object, field: str) -> list[Mapping[str, Any]]:
    if not isinstance(value, list) or not all(isinstance(item, Mapping) for item in value):
        raise ValueError(f"edited transcript {field} must be a list of objects")
    return value


def _timed(item: Mapping[str, Any], field: str) -> TimedWord:
    text, start, end = item.get("text"), _seconds(item.get("start")), _seconds(item.get("end"))
    if not isinstance(text, str) or start is None or end is None or end < start:
        raise ValueError(f"edited transcript {field} need text and finite start <= end")
    return TimedWord(text, start, end)


def _seconds(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value):
        return float(value)
    return None
