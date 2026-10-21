"""Segments and sequences: what a learner reads and how the take moves through it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Annotated, Any, ClassVar, Literal, TypeAlias

from annotated_types import MaxLen, MinLen

from vocal_analyzer.exercises.parsing import array, boolean, mapping, string

FeedbackVisibility: TypeAlias = Literal["default", "shown", "hidden"]
SegmentAdvance: TypeAlias = Literal["manual", "steady", "loop", "take"]
SequenceEnd: TypeAlias = Literal["wrap", "stop", "finish"]
SequenceStart: TypeAlias = Literal["first", "daily"]


@dataclass(frozen=True)
class Segment:
    # Read by the generated realtime contracts, so the browser rejects what from_dict rejects.
    __pydantic_config__: ClassVar[dict[str, Any]] = {"extra": "forbid"}
    id: Annotated[str, MinLen(1), MaxLen(32)]
    text: str | None = None
    title: str | None = None
    instruction: str | None = None
    syllables: tuple[str, ...] = ()
    feedback: FeedbackVisibility = "default"
    shows_supplied_text: bool = False
    advance: SegmentAdvance = "manual"

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip() or len(self.id) > 32:
            raise ValueError("segment id must be 1-32 characters")
        for name in ("text", "title", "instruction"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise ValueError(f"{name} must be a string or null")
        if any(not isinstance(s, str) or not s.strip() for s in self.syllables):
            raise ValueError("syllables must be non-blank strings")
        object.__setattr__(self, "syllables", tuple(self.syllables))
        boolean("shows_supplied_text", self.shows_supplied_text)
        if self.shows_supplied_text and self.text is not None:
            raise ValueError("text must be null when shows_supplied_text is true")
        if self.feedback not in ("default", "shown", "hidden"):
            raise ValueError("unsupported feedback")
        if self.advance not in ("manual", "steady", "loop", "take"):
            raise ValueError("unsupported advance")

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "syllables": list(self.syllables)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, path: str = "segment") -> Segment:
        mapping(data, cls, path)
        try:
            return cls(
                id=string(data, "id"),
                text=data.get("text"),
                title=data.get("title"),
                instruction=data.get("instruction"),
                syllables=tuple(array(data, "syllables")),
                feedback=data.get("feedback", "default"),
                shows_supplied_text=data.get("shows_supplied_text", False),
                advance=data.get("advance", "manual"),
            )
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from None


@dataclass(frozen=True)
class SegmentSequence:
    __pydantic_config__: ClassVar[dict[str, Any]] = {"extra": "forbid"}
    id: Annotated[str, MinLen(1)]
    title: str
    segments: Annotated[tuple[Segment, ...], MinLen(1)]
    end: SequenceEnd
    start: SequenceStart
    description: str = ""
    group: str | None = None
    supplied_group: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("sequence id must be non-empty")
        if not isinstance(self.title, str) or not isinstance(self.description, str):
            raise ValueError("title and description must be strings")
        if self.end not in ("wrap", "stop", "finish"):
            raise ValueError("unsupported end")
        if self.start not in ("first", "daily"):
            raise ValueError("unsupported start")
        if not self.segments:
            raise ValueError("segments must not be empty")
        object.__setattr__(self, "segments", tuple(self.segments))
        ids = [segment.id for segment in self.segments]
        if len(set(ids)) != len(ids):
            raise ValueError("segment ids must be unique")
        for name in ("group", "supplied_group"):
            value = getattr(self, name)
            if value is not None and (not isinstance(value, str) or not value.strip()):
                raise ValueError(f"{name} must be a non-empty string or null")
        if any(s.shows_supplied_text for s in self.segments) and not self.supplied_group:
            raise ValueError("shows_supplied_text requires supplied_group")

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "segments": [s.to_dict() for s in self.segments]}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any], *, path: str = "sequence") -> SegmentSequence:
        mapping(data, cls, path)
        segments = tuple(
            Segment.from_dict(row, path=f"{path}.segments[{index}]")
            for index, row in enumerate(array(data, "segments"))
        )
        try:
            return cls(
                id=string(data, "id"),
                title=string(data, "title"),
                segments=segments,
                end=string(data, "end"),  # type: ignore[arg-type]
                start=string(data, "start"),  # type: ignore[arg-type]
                description=data.get("description", ""),
                group=data.get("group"),
                supplied_group=data.get("supplied_group"),
            )
        except ValueError as exc:
            raise ValueError(f"{path}: {exc}") from None
