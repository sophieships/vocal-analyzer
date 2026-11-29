"""Data models for time-series visualization data."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, TypeAlias

AlignmentLayerState: TypeAlias = Literal["available", "unavailable", "error"]


@dataclass
class SegmentLayerStatus:
    """Availability state for one aligned segment layer."""

    state: AlignmentLayerState
    reason: str
    message: str | None = None

    def to_dict(self) -> dict[str, str]:
        result = {"state": self.state, "reason": self.reason}
        if self.message is not None:
            result["message"] = self.message
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SegmentLayerStatus:
        return cls(
            state=data["state"],
            reason=data["reason"],
            message=data.get("message"),
        )


@dataclass
class WordSegment:
    """A transcribed word with timing info for timeline display.

    This class intentionally duplicates the field shape of
    ``vocal_analyzer.models.transcription.TranscriptSegment``. They look
    alike today but mean different things and are expected to drift:

    * ``TranscriptSegment`` is the engine-level Whisper output. It will
      grow language-model fields over time (no_speech_prob, language
      hint, optional confidence) that timeline rendering does not need.
    * ``WordSegment`` is the render-safe subset that the Canvas
      timeline serializes into the dashboard payload. It will stay
      narrow (text + timing) so the frontend can rely on a stable
      shape regardless of what Whisper grows on the engine side.

    Collapsing them now would either force unwanted Whisper metadata
    into the timeline payload or force premature abstraction. The
    duplication is the contract.
    """

    text: str
    start: float
    end: float

    def to_dict(self) -> dict[str, object]:
        return {"text": self.text, "start": self.start, "end": self.end}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> WordSegment:
        return cls(text=data["text"], start=data["start"], end=data["end"])


@dataclass
class PhoneSegment:
    """A phone-level interval from an optional forced-alignment backend.

    ``word_index`` is the transcript word the phone belongs to and ``confidence`` the backend's
    own 0..1 score for it; both are None for a backend that does not give them and for phones
    stored before 15 Nov 2026, and ``to_dict`` leaves them out then.
    """

    label: str
    start: float
    end: float
    word_text: str | None = None
    word_index: int | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, object]:
        result = {"label": self.label, "start": self.start, "end": self.end}
        if self.word_text is not None:
            result["word_text"] = self.word_text
        if self.word_index is not None:
            result["word_index"] = self.word_index
        if self.confidence is not None:
            result["confidence"] = self.confidence
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PhoneSegment:
        return cls(
            label=data["label"],
            start=data["start"],
            end=data["end"],
            word_text=data.get("word_text"),
            word_index=data.get("word_index"),
            confidence=data.get("confidence"),
        )


@dataclass
class AlignedVowelSegment:
    """A vowel phone interval normalized for future per-vowel analysis.

    ``vowel_class`` comes from the dictionary vowel when a phone aligner made the interval.
    ``stress`` is the dictionary stress digit (0, 1 or 2); ``word_index`` and ``confidence`` are
    as on :class:`PhoneSegment`. The three are None when unknown and left out of ``to_dict``.
    """

    label: str
    start: float
    end: float
    word_text: str | None = None
    vowel_class: str | None = None
    stress: int | None = None
    word_index: int | None = None
    confidence: float | None = None

    def to_dict(self) -> dict[str, object]:
        result = {"label": self.label, "start": self.start, "end": self.end}
        optional = {
            "word_text": self.word_text,
            "vowel_class": self.vowel_class,
            "stress": self.stress,
            "word_index": self.word_index,
            "confidence": self.confidence,
        }
        result.update({key: value for key, value in optional.items() if value is not None})
        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AlignedVowelSegment:
        return cls(
            label=data["label"],
            start=data["start"],
            end=data["end"],
            word_text=data.get("word_text"),
            vowel_class=data.get("vowel_class"),
            stress=data.get("stress"),
            word_index=data.get("word_index"),
            confidence=data.get("confidence"),
        )


@dataclass
class AlignmentData:
    """Aligned segment layers exposed by the web API.

    Word intervals can come from the transcript backend today. Phone and
    vowel intervals remain optional layers so unavailable models/languages
    can be represented without breaking word-only or no-transcript flows.
    """

    backend_name: str | None
    requested_backend: str | None
    language: str | None
    word_status: SegmentLayerStatus
    phone_status: SegmentLayerStatus
    vowel_status: SegmentLayerStatus
    word_segments: list[WordSegment] = field(default_factory=list)
    phone_segments: list[PhoneSegment] = field(default_factory=list)
    vowel_segments: list[AlignedVowelSegment] = field(default_factory=list)

    def __post_init__(self) -> None:
        layers = (
            ("word_status", self.word_status, self.word_segments),
            ("phone_status", self.phone_status, self.phone_segments),
            ("vowel_status", self.vowel_status, self.vowel_segments),
        )
        for name, status, segments in layers:
            if status.state == "available" and not segments:
                raise ValueError(f"{name} is available but has no segments")

    def to_dict(self) -> dict[str, object]:
        return {
            "backend_name": self.backend_name,
            "requested_backend": self.requested_backend,
            "language": self.language,
            "word_status": self.word_status.to_dict(),
            "phone_status": self.phone_status.to_dict(),
            "vowel_status": self.vowel_status.to_dict(),
            "word_segments": [segment.to_dict() for segment in self.word_segments],
            "phone_segments": [segment.to_dict() for segment in self.phone_segments],
            "vowel_segments": [segment.to_dict() for segment in self.vowel_segments],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AlignmentData:
        return cls(
            backend_name=data.get("backend_name"),
            requested_backend=data.get("requested_backend"),
            language=data.get("language"),
            word_status=SegmentLayerStatus.from_dict(data["word_status"]),
            phone_status=SegmentLayerStatus.from_dict(data["phone_status"]),
            vowel_status=SegmentLayerStatus.from_dict(data["vowel_status"]),
            word_segments=[
                WordSegment.from_dict(segment) for segment in data.get("word_segments", [])
            ],
            phone_segments=[
                PhoneSegment.from_dict(segment) for segment in data.get("phone_segments", [])
            ],
            vowel_segments=[
                AlignedVowelSegment.from_dict(segment) for segment in data.get("vowel_segments", [])
            ],
        )


@dataclass
class TimelineData:
    """Frame-by-frame contour data for the web timeline visualization."""

    duration: float
    pitch_contour: list[tuple[float, float | None]]
    """(time, f0_hz_or_none) pairs from Praat pitch analysis.

    ``f0`` is ``None`` only when Praat reports NaN for that frame (its
    native unvoiced decision). Voiced regions are dense numeric points;
    unvoiced regions are sparse. See ``extract_timeline`` for the gating
    asymmetry between this and ``formant_tracks``.
    """

    formant_tracks: list[tuple[float, float | None, float | None, float | None]]
    """(time, f1, f2, f3) pairs from Praat formant analysis.

    Each formant value is ``None`` whenever the timestamp is outside the
    voicing tolerance of any voiced frame, **even if** the LPC fit
    produced a finite value. The asymmetry vs ``pitch_contour`` is
    intentional and documented in ``extract_timeline``.
    """

    intensity_contour: list[tuple[float, float]]
    """(time, dB) pairs from Praat intensity analysis."""

    waveform_samples: list[float]
    """Downsampled amplitude envelope for waveform display (~4000 points)."""

    waveform_sample_rate: float
    """Effective sample rate of the downsampled waveform (samples per second)."""

    word_segments: list[WordSegment] = field(default_factory=list)
    """Word-level transcript segments from Whisper (if available)."""

    phone_segments: list[PhoneSegment] = field(default_factory=list)
    """Phone-level forced-alignment intervals (if available)."""

    vowel_segments: list[AlignedVowelSegment] = field(default_factory=list)
    """Vowel phone intervals normalized for future vowel-aware analysis."""

    def to_dict(self) -> dict[str, object]:
        return {
            "duration": self.duration,
            "pitch_contour": [[t, f0] for t, f0 in self.pitch_contour],
            "formant_tracks": [[t, f1, f2, f3] for t, f1, f2, f3 in self.formant_tracks],
            "intensity_contour": [[t, db] for t, db in self.intensity_contour],
            "waveform_samples": self.waveform_samples,
            "waveform_sample_rate": self.waveform_sample_rate,
            "word_segments": [w.to_dict() for w in self.word_segments],
            "phone_segments": [p.to_dict() for p in self.phone_segments],
            "vowel_segments": [v.to_dict() for v in self.vowel_segments],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> TimelineData:
        return cls(
            duration=data["duration"],
            pitch_contour=[(t, f0) for t, f0 in data["pitch_contour"]],
            formant_tracks=[(t, f1, f2, f3) for t, f1, f2, f3 in data["formant_tracks"]],
            intensity_contour=[(t, db) for t, db in data["intensity_contour"]],
            waveform_samples=data["waveform_samples"],
            waveform_sample_rate=data["waveform_sample_rate"],
            word_segments=[WordSegment.from_dict(w) for w in data.get("word_segments", [])],
            phone_segments=[PhoneSegment.from_dict(p) for p in data.get("phone_segments", [])],
            vowel_segments=[
                AlignedVowelSegment.from_dict(v) for v in data.get("vowel_segments", [])
            ],
        )
