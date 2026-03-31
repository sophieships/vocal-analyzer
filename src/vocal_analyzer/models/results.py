"""Core data models for analysis results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class VowelSegment:
    """A detected vowel segment with per-segment formant values."""

    start_time: float
    end_time: float
    duration: float
    f1: float
    f2: float
    f3: float
    stability_score: float  # 0.0-1.0, how stable formants were in this segment
    vowel_class: str  # e.g. "close-front", "open", "mid-central"

    def to_dict(self) -> dict:
        return {
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration": self.duration,
            "f1": self.f1,
            "f2": self.f2,
            "f3": self.f3,
            "stability_score": self.stability_score,
            "vowel_class": self.vowel_class,
        }

    @classmethod
    def from_dict(cls, data: dict) -> VowelSegment:
        return cls(
            start_time=data["start_time"],
            end_time=data["end_time"],
            duration=data["duration"],
            f1=data["f1"],
            f2=data["f2"],
            f3=data["f3"],
            stability_score=data["stability_score"],
            vowel_class=data["vowel_class"],
        )


@dataclass
class VowelClassSummary:
    """Aggregated formant statistics for a vowel class."""

    vowel_class: str
    count: int
    f1_median: float
    f2_median: float
    f3_median: float
    f1_std: float
    f2_std: float
    classification: str  # "masculine", "androgynous", or "feminine" based on F2

    def to_dict(self) -> dict:
        return {
            "vowel_class": self.vowel_class,
            "count": self.count,
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "f1_std": self.f1_std,
            "f2_std": self.f2_std,
            "classification": self.classification,
        }

    @classmethod
    def from_dict(cls, data: dict) -> VowelClassSummary:
        return cls(
            vowel_class=data["vowel_class"],
            count=data["count"],
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=data["f3_median"],
            f1_std=data["f1_std"],
            f2_std=data["f2_std"],
            classification=data["classification"],
        )


@dataclass
class AudioInfo:
    """Metadata about the analyzed audio file."""

    duration_seconds: float
    sample_rate: int
    num_channels: int
    file_path: str

    def to_dict(self) -> dict:
        return {
            "duration_seconds": self.duration_seconds,
            "sample_rate": self.sample_rate,
            "num_channels": self.num_channels,
            "file_path": self.file_path,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AudioInfo:
        return cls(
            duration_seconds=data["duration_seconds"],
            sample_rate=data["sample_rate"],
            num_channels=data["num_channels"],
            file_path=data["file_path"],
        )


@dataclass
class PitchResult:
    """Fundamental frequency (F0) analysis results."""

    mean: float
    median: float
    min: float
    max: float
    std_dev: float
    range: float
    percentage_voiced: float  # 0.0 to 1.0

    def to_dict(self) -> dict:
        return {
            "mean": self.mean,
            "median": self.median,
            "min": self.min,
            "max": self.max,
            "std_dev": self.std_dev,
            "range": self.range,
            "percentage_voiced": self.percentage_voiced,
        }

    @classmethod
    def from_dict(cls, data: dict) -> PitchResult:
        return cls(
            mean=data["mean"],
            median=data["median"],
            min=data["min"],
            max=data["max"],
            std_dev=data["std_dev"],
            range=data["range"],
            percentage_voiced=data["percentage_voiced"],
        )


@dataclass
class FormantResult:
    """Formant frequency analysis results with optional vowel segmentation."""

    f1_median: float
    f2_median: float
    f3_median: float
    num_voiced_frames: int
    vowel_segments: list[VowelSegment] = field(default_factory=list)
    vowel_summaries: list[VowelClassSummary] = field(default_factory=list)

    def to_dict(self) -> dict:
        result = {
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "num_voiced_frames": self.num_voiced_frames,
        }
        if self.vowel_segments:
            result["vowel_segments"] = [s.to_dict() for s in self.vowel_segments]
        if self.vowel_summaries:
            result["vowel_summaries"] = [s.to_dict() for s in self.vowel_summaries]
        return result

    @classmethod
    def from_dict(cls, data: dict) -> FormantResult:
        segments = [
            VowelSegment.from_dict(s) for s in data.get("vowel_segments", [])
        ]
        summaries = [
            VowelClassSummary.from_dict(s) for s in data.get("vowel_summaries", [])
        ]
        return cls(
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=data["f3_median"],
            num_voiced_frames=data["num_voiced_frames"],
            vowel_segments=segments,
            vowel_summaries=summaries,
        )


@dataclass
class HarmonicityResult:
    """Harmonics-to-noise ratio (HNR) analysis results."""

    mean_hnr_db: float

    def to_dict(self) -> dict:
        return {"mean_hnr_db": self.mean_hnr_db}

    @classmethod
    def from_dict(cls, data: dict) -> HarmonicityResult:
        return cls(mean_hnr_db=data["mean_hnr_db"])


@dataclass
class AnalysisResult:
    """Complete analysis result for a single audio recording."""

    audio_info: AudioInfo
    pitch: PitchResult
    formants: FormantResult
    harmonicity: HarmonicityResult
    timestamp: str = field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )

    def to_dict(self) -> dict:
        return {
            "audio_info": self.audio_info.to_dict(),
            "pitch": self.pitch.to_dict(),
            "formants": self.formants.to_dict(),
            "harmonicity": self.harmonicity.to_dict(),
            "timestamp": self.timestamp,
        }

    @classmethod
    def from_dict(cls, data: dict) -> AnalysisResult:
        return cls(
            audio_info=AudioInfo.from_dict(data["audio_info"]),
            pitch=PitchResult.from_dict(data["pitch"]),
            formants=FormantResult.from_dict(data["formants"]),
            harmonicity=HarmonicityResult.from_dict(data["harmonicity"]),
            timestamp=data["timestamp"],
        )
