"""Core data models for analysis results."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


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
    """Formant frequency analysis results (median over voiced frames)."""

    f1_median: float
    f2_median: float
    f3_median: float
    num_voiced_frames: int

    def to_dict(self) -> dict:
        return {
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "num_voiced_frames": self.num_voiced_frames,
        }

    @classmethod
    def from_dict(cls, data: dict) -> FormantResult:
        return cls(
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=data["f3_median"],
            num_voiced_frames=data["num_voiced_frames"],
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
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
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
