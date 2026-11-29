"""Data models for Whisper transcription results."""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any

from annotated_types import Ge, Le

#: Whisper's probability for a word, 0..1.
WordProbability = Annotated[float, Ge(0), Le(1)]


@dataclass
class TranscriptSegment:
    """A single word or segment from the transcript with timing info.

    This is the engine-level Whisper output. It is expected to grow
    over time as more Whisper metadata becomes useful (no_speech_prob,
    language detection, etc.). ``probability`` is Whisper's confidence in
    the word, 0..1, to the thousandth; it is None for a word Whisper did not
    give (an aligner's or the person's) and for transcripts stored before
    Whisper's probability was kept, and ``to_dict`` leaves it out then. ``joins_previous`` is
    true for a word Whisper wrote without a leading space, so it continues the word before it
    ("P" then ".D.," reads "P.D.,"); ``to_dict`` writes it only when true, and a transcript
    stored before 4 Nov 2026 reads every word as a new one. The render-safe
    counterpart used by the Canvas timeline lives in
    ``vocal_analyzer.models.timeline.WordSegment`` and intentionally
    stays narrower so the frontend payload shape is stable.
    """

    text: str
    start: float  # seconds
    end: float  # seconds
    probability: WordProbability | None = None
    joins_previous: bool = False

    def to_dict(self) -> dict[str, object]:
        data = {"text": self.text, "start": self.start, "end": self.end}
        if self.probability is not None:
            data["probability"] = self.probability
        if self.joins_previous:
            data["joins_previous"] = True
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranscriptSegment:
        return cls(
            text=data["text"],
            start=data["start"],
            end=data["end"],
            probability=data.get("probability"),
            joins_previous=data.get("joins_previous") is True,
        )


def joined_text(words: Iterable[TranscriptSegment]) -> str:
    """The words as one text: a space between two words, none before a word that joins the
    word before it."""
    return "".join(
        ("" if i == 0 or word.joins_previous else " ") + word.text
        for i, word in enumerate(words)
    )


def check_word_intervals(segments: Sequence[TranscriptSegment]) -> None:
    """Raise ValueError unless every word is a recording-relative interval: finite seconds
    from the recording's start, ``0 <= start <= end``, and starting no earlier than the word
    before it. A zero-length word is allowed: the edit rule gives an unplaced insertion one."""
    previous_start = 0.0
    for segment in segments:
        start, end = segment.start, segment.end
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError(f"Word {segment.text!r} has a non-finite time ({start}, {end}).")
        if start < 0 or end < start:
            raise ValueError(f"Word {segment.text!r} has an invalid interval ({start}, {end}).")
        if start < previous_start:
            raise ValueError(
                f"Word {segment.text!r} starts at {start}, before the word before it "
                f"({previous_start})."
            )
        previous_start = start


@dataclass
class NonSpeechSpan:
    """A voiced stretch with no transcribed word, such as humming or a chant, in seconds."""

    start: float
    end: float

    def to_dict(self) -> dict[str, float]:
        return {"start": self.start, "end": self.end}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> NonSpeechSpan:
        return cls(start=data["start"], end=data["end"])


@dataclass
class VowelFormant:
    """Formant measurements for a specific segment of speech."""

    segment: TranscriptSegment
    f1_median: float | None
    f2_median: float | None
    f3_median: float | None
    num_frames: int

    def to_dict(self) -> dict[str, object]:
        return {
            "segment": self.segment.to_dict(),
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "num_frames": self.num_frames,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VowelFormant:
        return cls(
            segment=TranscriptSegment.from_dict(data["segment"]),
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=data["f3_median"],
            num_frames=data["num_frames"],
        )


@dataclass
class TranscriptResult:
    """Complete transcription result with optional per-segment formants.

    The one transcript shape every transcription backend produces: the installed app's
    faster-whisper and mlx, and the browser's whisper.cpp candidate, which no build enables
    until #1255 admits it. ``model_name``, ``backend_name`` and ``method_version`` (the
    backend's entry in ``TRANSCRIPTION_METHOD_VERSIONS``) identify how the words were made;
    ``language`` is the Whisper language code they were decoded in. ``backend_name`` is None
    for the person's edited words; ``language`` and ``method_version`` are None for those and
    for a transcript stored before 4 Nov 2026, and ``to_dict`` leaves them out then.
    """

    full_text: str
    segments: list[TranscriptSegment]
    model_name: str
    vowel_formants: list[VowelFormant]
    backend_name: str | None = None
    non_speech_spans: list[NonSpeechSpan] = field(default_factory=list)
    language: str | None = None
    method_version: str | None = None

    def to_dict(self) -> dict[str, object]:
        data: dict[str, object] = {
            "full_text": self.full_text,
            "segments": [s.to_dict() for s in self.segments],
            "model_name": self.model_name,
            "backend_name": self.backend_name,
            "vowel_formants": [v.to_dict() for v in self.vowel_formants],
            "non_speech_spans": [span.to_dict() for span in self.non_speech_spans],
        }
        if self.language is not None:
            data["language"] = self.language
        if self.method_version is not None:
            data["method_version"] = self.method_version
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TranscriptResult:
        return cls(
            full_text=data["full_text"],
            segments=[TranscriptSegment.from_dict(s) for s in data["segments"]],
            model_name=data["model_name"],
            vowel_formants=[VowelFormant.from_dict(v) for v in data["vowel_formants"]],
            backend_name=data.get("backend_name"),
            non_speech_spans=[
                NonSpeechSpan.from_dict(span) for span in data.get("non_speech_spans", [])
            ],
            language=data.get("language"),
            method_version=data.get("method_version"),
        )
