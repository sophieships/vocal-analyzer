"""Data models for time-series visualization data."""

from __future__ import annotations

from dataclasses import dataclass, field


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

    def to_dict(self) -> dict:
        return {"text": self.text, "start": self.start, "end": self.end}

    @classmethod
    def from_dict(cls, data: dict) -> WordSegment:
        return cls(text=data["text"], start=data["start"], end=data["end"])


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

    def to_dict(self) -> dict:
        return {
            "duration": self.duration,
            "pitch_contour": [
                [t, f0] for t, f0 in self.pitch_contour
            ],
            "formant_tracks": [
                [t, f1, f2, f3] for t, f1, f2, f3 in self.formant_tracks
            ],
            "intensity_contour": [
                [t, db] for t, db in self.intensity_contour
            ],
            "waveform_samples": self.waveform_samples,
            "waveform_sample_rate": self.waveform_sample_rate,
            "word_segments": [w.to_dict() for w in self.word_segments],
        }

    @classmethod
    def from_dict(cls, data: dict) -> TimelineData:
        return cls(
            duration=data["duration"],
            pitch_contour=[(t, f0) for t, f0 in data["pitch_contour"]],
            formant_tracks=[
                (t, f1, f2, f3) for t, f1, f2, f3 in data["formant_tracks"]
            ],
            intensity_contour=[(t, db) for t, db in data["intensity_contour"]],
            waveform_samples=data["waveform_samples"],
            waveform_sample_rate=data["waveform_sample_rate"],
            word_segments=[WordSegment.from_dict(w) for w in data.get("word_segments", [])],
        )
