"""Core data models for analysis results."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from math import isfinite
from typing import Literal, TypeAlias, cast

import numpy as np

from vocal_analyzer.models.acoustics import (
    MAX_CREDIBLE_VTL_CM,
    VTL_SPEED_OF_SOUND_CM_S,
)
from vocal_analyzer.models.profiles import BUILTIN_PROFILES, DEFAULT_PROFILE_KEY

logger = logging.getLogger(__name__)

VowelClassName: TypeAlias = Literal[
    "close-front",
    "mid-front",
    "open",
    "mid-back",
    "close-back",
    "mid-central",
]
VALID_VOWEL_CLASS_NAMES: tuple[VowelClassName, ...] = (
    "close-front",
    "mid-front",
    "open",
    "mid-back",
    "close-back",
    "mid-central",
)
PreferredMetricName: TypeAlias = Literal[
    "residual_h1",
    "h1_a3",
    "corrected_h1_h2",
    "raw_h1_h2",
]
VALID_PREFERRED_METRICS: tuple[PreferredMetricName, ...] = (
    "residual_h1",
    "h1_a3",
    "corrected_h1_h2",
    "raw_h1_h2",
)
VTL_CONSISTENCY_TOLERANCE_CM = 0.05

ConfidenceLevel: TypeAlias = Literal["high", "moderate", "low", "unavailable"]
VALID_CONFIDENCE_LEVELS: tuple[ConfidenceLevel, ...] = (
    "high",
    "moderate",
    "low",
    "unavailable",
)

F0TiltCoherenceClass: TypeAlias = Literal["matched", "neutral", "divergent"]
VALID_F0_TILT_COHERENCE_CLASSES: tuple[F0TiltCoherenceClass, ...] = (
    "matched",
    "neutral",
    "divergent",
)

SibilantMethodName: TypeAlias = Literal["energy", "word_gated", "phone_gated"]
VALID_SIBILANT_METHODS: tuple[SibilantMethodName, ...] = (
    "energy",
    "word_gated",
    "phone_gated",
)


def _deserialize_optional_f3(value: float | None) -> float | None:
    """Normalize legacy F3 sentinels to an explicit missing value."""
    if value in (None, 0.0):
        return None
    return value


def _deserialize_optional_positive(value: float | None) -> float | None:
    """Normalize optional positive-only metrics to an explicit missing value."""
    if value is None or value <= 0:
        return None
    return value


def _deserialize_optional_finite(value: float | None) -> float | None:
    """Normalize optional finite metrics to an explicit missing value."""
    if value is None:
        return None
    if not isfinite(value):
        return None
    return value


def _expected_vtl_cm(formant_dispersion_hz: float) -> float:
    """Return the rounded VTL implied by one dispersion value."""
    return round(VTL_SPEED_OF_SOUND_CM_S / (2.0 * formant_dispersion_hz), 2)


def _validate_vowel_class_name(value: str) -> VowelClassName:
    if value not in VALID_VOWEL_CLASS_NAMES:
        raise ValueError(f"Unsupported vowel_class '{value}'")
    return value


@dataclass
class VowelSegment:
    """A detected vowel segment with per-segment formant values."""

    start_time: float
    end_time: float
    duration: float
    f1: float
    f2: float
    f3: float | None
    stability_score: float  # 0.0-1.0, how stable formants were in this segment
    vowel_class: VowelClassName

    def __post_init__(self) -> None:
        object.__setattr__(self, "vowel_class", _validate_vowel_class_name(self.vowel_class))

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
            f3=_deserialize_optional_f3(data.get("f3")),
            stability_score=data["stability_score"],
            vowel_class=data["vowel_class"],
        )


@dataclass
class VowelClassSummary:
    """Aggregated formant statistics for a vowel class."""

    vowel_class: VowelClassName
    count: int
    f1_median: float
    f2_median: float
    f3_median: float | None
    f1_std: float
    f2_std: float

    def __post_init__(self) -> None:
        object.__setattr__(self, "vowel_class", _validate_vowel_class_name(self.vowel_class))

    def to_dict(self) -> dict:
        return {
            "vowel_class": self.vowel_class,
            "count": self.count,
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "f1_std": self.f1_std,
            "f2_std": self.f2_std,
        }

    @classmethod
    def from_dict(cls, data: dict) -> VowelClassSummary:
        return cls(
            vowel_class=data["vowel_class"],
            count=data["count"],
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=_deserialize_optional_f3(data.get("f3_median")),
            f1_std=data["f1_std"],
            f2_std=data["f2_std"],
        )


@dataclass
class FormantAggregate:
    """Three-formant aggregate used as the per-vowel analysis summary.

    Also returned transiently by ``FormantResult.primary_aggregate()`` to
    provide a uniform interface across analysis modes.
    """

    f1_median: float
    f2_median: float
    f3_median: float | None

    def to_dict(self) -> dict:
        return {
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
        }

    @classmethod
    def from_dict(cls, data: dict) -> FormantAggregate:
        return cls(
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=_deserialize_optional_f3(data.get("f3_median")),
        )


@dataclass
class WholeRecordingFormantAnalysis:
    """Whole-recording voiced-frame formant medians."""

    f1_median: float
    f2_median: float
    f3_median: float
    num_voiced_frames: int
    f4_median: float | None = None
    formant_ceiling_hz: float | None = None
    formant_dispersion_hz: float | None = None
    vtl_cm: float | None = None

    def __post_init__(self) -> None:
        optional_positive_fields = {
            "f4_median": self.f4_median,
            "formant_ceiling_hz": self.formant_ceiling_hz,
            "formant_dispersion_hz": self.formant_dispersion_hz,
            "vtl_cm": self.vtl_cm,
        }
        for name, value in optional_positive_fields.items():
            if value is not None and value <= 0:
                raise ValueError(f"{name} must be positive when provided, got {value}")

        if (self.formant_dispersion_hz is None) != (self.vtl_cm is None):
            raise ValueError(
                "formant_dispersion_hz and vtl_cm must be present together or both omitted"
            )

        if self.formant_dispersion_hz is not None and self.vtl_cm is not None:
            expected_vtl_cm = _expected_vtl_cm(self.formant_dispersion_hz)
            if self.vtl_cm > MAX_CREDIBLE_VTL_CM:
                raise ValueError(
                    f"vtl_cm must not exceed {MAX_CREDIBLE_VTL_CM} cm, got {self.vtl_cm}"
                )
            if abs(self.vtl_cm - expected_vtl_cm) > VTL_CONSISTENCY_TOLERANCE_CM:
                raise ValueError(
                    "vtl_cm must match the value implied by formant_dispersion_hz "
                    f"within {VTL_CONSISTENCY_TOLERANCE_CM} cm"
                )

    def to_dict(self) -> dict:
        result = {
            "f1_median": self.f1_median,
            "f2_median": self.f2_median,
            "f3_median": self.f3_median,
            "num_voiced_frames": self.num_voiced_frames,
        }
        if self.f4_median is not None:
            result["f4_median"] = self.f4_median
        if self.formant_ceiling_hz is not None:
            result["formant_ceiling_hz"] = self.formant_ceiling_hz
        if self.formant_dispersion_hz is not None:
            result["formant_dispersion_hz"] = self.formant_dispersion_hz
        if self.vtl_cm is not None:
            result["vtl_cm"] = self.vtl_cm
        return result

    @classmethod
    def from_dict(cls, data: dict) -> WholeRecordingFormantAnalysis:
        return cls(
            f1_median=data["f1_median"],
            f2_median=data["f2_median"],
            f3_median=data["f3_median"],
            num_voiced_frames=data["num_voiced_frames"],
            f4_median=_deserialize_optional_positive(data.get("f4_median")),
            formant_ceiling_hz=_deserialize_optional_positive(data.get("formant_ceiling_hz")),
            formant_dispersion_hz=_deserialize_optional_positive(data.get("formant_dispersion_hz")),
            vtl_cm=_deserialize_optional_positive(data.get("vtl_cm")),
        )


@dataclass(frozen=True)
class PerVowelEvidence:
    """Coverage evidence for a per-vowel formant analysis.

    Descriptive-only — captures how many segments / vowel classes a result
    was built from, and which language model's vowel centres were used to
    group them. Attached to :class:`PerVowelFormantAnalysis` so renderers
    can flag narrow-coverage results without re-counting the lists.
    """

    segment_count: int
    vowel_class_count: int
    mean_stability: float | None = None
    # Name of the vowel-classification heuristic / language model whose
    # centres were used to group segments. "english_heuristic" is the
    # default today; kept as a field so future goal-profile work can
    # record that a non-English inventory was applied.
    language_model: str = "english_heuristic"

    def __post_init__(self) -> None:
        if self.segment_count < 0:
            raise ValueError("segment_count must be non-negative")
        if self.vowel_class_count < 0:
            raise ValueError("vowel_class_count must be non-negative")
        if self.mean_stability is not None and not isfinite(self.mean_stability):
            raise ValueError("mean_stability must be finite when provided")

    def to_dict(self) -> dict:
        result = {
            "segment_count": self.segment_count,
            "vowel_class_count": self.vowel_class_count,
            "language_model": self.language_model,
        }
        if self.mean_stability is not None:
            result["mean_stability"] = self.mean_stability
        return result

    @classmethod
    def from_dict(cls, data: dict) -> PerVowelEvidence:
        return cls(
            segment_count=int(data.get("segment_count", 0)),
            vowel_class_count=int(data.get("vowel_class_count", 0)),
            mean_stability=_deserialize_optional_finite(data.get("mean_stability")),
            language_model=str(data.get("language_model", "english_heuristic")),
        )


@dataclass
class PerVowelFormantAnalysis:
    """Per-vowel segmented formant analysis."""

    aggregate: FormantAggregate
    vowel_segments: list[VowelSegment] = field(default_factory=list)
    vowel_summaries: list[VowelClassSummary] = field(default_factory=list)
    evidence: PerVowelEvidence | None = None
    formant_ceiling_hz: float | None = None

    def to_dict(self) -> dict:
        result: dict[str, object] = {
            "aggregate": self.aggregate.to_dict(),
        }
        if self.formant_ceiling_hz is not None:
            result["formant_ceiling_hz"] = self.formant_ceiling_hz
        if self.vowel_segments:
            result["vowel_segments"] = [s.to_dict() for s in self.vowel_segments]
        if self.vowel_summaries:
            result["vowel_summaries"] = [s.to_dict() for s in self.vowel_summaries]
        if self.evidence is not None:
            result["evidence"] = self.evidence.to_dict()
        return result

    @classmethod
    def from_dict(cls, data: dict) -> PerVowelFormantAnalysis:
        evidence_payload = data.get("evidence")
        evidence: PerVowelEvidence | None
        if isinstance(evidence_payload, dict):
            # PerVowelEvidence.__post_init__ raises on negative counts or
            # non-finite stability. Fall back to None on any corruption so
            # one bad stored payload cannot sink the whole AnalysisResult
            # round-trip (parallel to how malformed metric_evidence entries
            # are skipped in AnalysisResult.from_dict).
            try:
                evidence = PerVowelEvidence.from_dict(evidence_payload)
            except (ValueError, TypeError) as exc:
                logger.warning(
                    "Malformed per-vowel evidence payload (%s); ignoring.",
                    exc,
                )
                evidence = None
        elif evidence_payload is None:
            evidence = None
        else:
            logger.warning(
                "per-vowel evidence payload is %s, not dict; ignoring.",
                type(evidence_payload).__name__,
            )
            evidence = None
        return cls(
            aggregate=FormantAggregate.from_dict(data["aggregate"]),
            formant_ceiling_hz=_deserialize_optional_positive(data.get("formant_ceiling_hz")),
            vowel_segments=[VowelSegment.from_dict(s) for s in data.get("vowel_segments", [])],
            vowel_summaries=[
                VowelClassSummary.from_dict(s) for s in data.get("vowel_summaries", [])
            ],
            evidence=evidence,
        )


@dataclass
class AudioInfo:
    """Metadata about the analyzed audio file."""

    duration_seconds: float
    sample_rate: int
    num_channels: int
    file_path: str
    recording_date: str | None = None
    # Approximate signal-to-noise ratio in dB, computed by
    # ``vocal_analyzer.engine.quality.estimate_snr_db``. Optional
    # because (a) older stored payloads don't have it, and (b) the
    # estimator returns None for degenerate inputs (silent / very
    # short / single-frame). Used to drive the ≥30 dB warning in
    # ``_build_measurement_warnings``; never gates any metric.
    estimated_snr_db: float | None = None

    def to_dict(self) -> dict:
        result = {
            "duration_seconds": self.duration_seconds,
            "sample_rate": self.sample_rate,
            "num_channels": self.num_channels,
            "file_path": self.file_path,
            "recording_date": self.recording_date,
        }
        if self.estimated_snr_db is not None:
            result["estimated_snr_db"] = self.estimated_snr_db
        return result

    @classmethod
    def from_dict(cls, data: dict) -> AudioInfo:
        return cls(
            duration_seconds=data["duration_seconds"],
            sample_rate=data["sample_rate"],
            num_channels=data["num_channels"],
            file_path=data["file_path"],
            recording_date=data.get("recording_date"),
            estimated_snr_db=data.get("estimated_snr_db"),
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
    std_dev_semitones: float | None = None
    effective_floor_hz: float | None = None
    effective_ceiling_hz: float | None = None
    # 5th-percentile voiced F0 — the "habitual lower limit" stat from
    # Leyns et al. 2024. The raw `min` field is dominated by single
    # Distribution-first F0 summary stats (2026 audit §1 / §9
    # medium-priority #5). The audit and the remediation plan both
    # prefer distributional summaries over raw min/max; adding these
    # lets the UI demote the min/max range to a secondary cue.
    #   - p5_hz/p25_hz/p75_hz/p95_hz: percentiles of voiced F0 in Hz
    #   - iqr_hz:                     p75 - p25
    #   - pitch_dynamism_quotient:    std_dev / mean (Leyns 2024 PDQ)
    # All are optional for compatibility with stored payloads from
    # before these fields existed.
    p5_hz: float | None = None
    p25_hz: float | None = None
    p75_hz: float | None = None
    p95_hz: float | None = None
    iqr_hz: float | None = None
    pitch_dynamism_quotient: float | None = None

    def to_dict(self) -> dict:
        result = {
            "mean": self.mean,
            "median": self.median,
            "min": self.min,
            "max": self.max,
            "std_dev": self.std_dev,
            "range": self.range,
            "percentage_voiced": self.percentage_voiced,
            "std_dev_semitones": self.std_dev_semitones,
        }
        if self.effective_floor_hz is not None:
            result["effective_floor_hz"] = self.effective_floor_hz
        if self.effective_ceiling_hz is not None:
            result["effective_ceiling_hz"] = self.effective_ceiling_hz
        for key in (
            "p5_hz",
            "p25_hz",
            "p75_hz",
            "p95_hz",
            "iqr_hz",
            "pitch_dynamism_quotient",
        ):
            value = getattr(self, key)
            if value is not None:
                result[key] = value
        return result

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
            std_dev_semitones=data.get("std_dev_semitones"),
            effective_floor_hz=data.get("effective_floor_hz"),
            effective_ceiling_hz=data.get("effective_ceiling_hz"),
            p5_hz=data.get("p5_hz"),
            p25_hz=data.get("p25_hz"),
            p75_hz=data.get("p75_hz"),
            p95_hz=data.get("p95_hz"),
            iqr_hz=data.get("iqr_hz"),
            pitch_dynamism_quotient=data.get("pitch_dynamism_quotient"),
        )


@dataclass
class FormantResult:
    """Formant frequency analysis results for one or more analysis modes."""

    whole_recording: WholeRecordingFormantAnalysis | None = None
    per_vowel: PerVowelFormantAnalysis | None = None

    def primary_aggregate(self) -> FormantAggregate | None:
        if self.whole_recording is not None:
            return FormantAggregate(
                f1_median=self.whole_recording.f1_median,
                f2_median=self.whole_recording.f2_median,
                f3_median=self.whole_recording.f3_median,
            )
        if self.per_vowel is not None:
            return self.per_vowel.aggregate
        return None

    def primary_source(self) -> str:
        """Return the analysis mode currently backing the flat aggregate fields."""
        if self.whole_recording is not None:
            return "whole-recording"
        if self.per_vowel is not None:
            return "per-vowel"
        return "unavailable"

    @property
    def f1_median(self) -> float:
        aggregate = self.primary_aggregate()
        return aggregate.f1_median if aggregate is not None else 0.0

    @property
    def f2_median(self) -> float:
        aggregate = self.primary_aggregate()
        return aggregate.f2_median if aggregate is not None else 0.0

    @property
    def f3_median(self) -> float | None:
        aggregate = self.primary_aggregate()
        return aggregate.f3_median if aggregate is not None else None

    @property
    def f4_median(self) -> float | None:
        return self.whole_recording.f4_median if self.whole_recording else None

    @property
    def formant_ceiling_hz(self) -> float | None:
        if self.whole_recording is not None:
            return self.whole_recording.formant_ceiling_hz
        return self.per_vowel.formant_ceiling_hz if self.per_vowel else None

    @property
    def formant_dispersion_hz(self) -> float | None:
        """Whole-recording baseline only; per-vowel aggregates are descriptive."""
        return self.whole_recording.formant_dispersion_hz if self.whole_recording else None

    @property
    def vtl_cm(self) -> float | None:
        return self.whole_recording.vtl_cm if self.whole_recording else None

    @property
    def num_voiced_frames(self) -> int:
        return self.whole_recording.num_voiced_frames if self.whole_recording else 0

    @property
    def vowel_segments(self) -> list[VowelSegment]:
        return self.per_vowel.vowel_segments if self.per_vowel else []

    @property
    def vowel_summaries(self) -> list[VowelClassSummary]:
        return self.per_vowel.vowel_summaries if self.per_vowel else []

    @property
    def available_modes(self) -> list[str]:
        modes: list[str] = []
        if self.whole_recording is not None:
            modes.append("whole_recording")
        if self.per_vowel is not None:
            modes.append("per_vowel")
        return modes

    def to_dict(self) -> dict:
        result: dict[str, object] = {"available_modes": self.available_modes}
        aggregate = self.primary_aggregate()
        if aggregate is not None:
            result.update(
                {
                    "f1_median": aggregate.f1_median,
                    "f2_median": aggregate.f2_median,
                    "f3_median": aggregate.f3_median,
                }
            )
        if self.f4_median is not None:
            result["f4_median"] = self.f4_median
        if self.formant_ceiling_hz is not None:
            result["formant_ceiling_hz"] = self.formant_ceiling_hz
        if self.formant_dispersion_hz is not None:
            result["formant_dispersion_hz"] = self.formant_dispersion_hz
        if self.vtl_cm is not None:
            result["vtl_cm"] = self.vtl_cm
        if self.whole_recording is not None:
            result["num_voiced_frames"] = self.whole_recording.num_voiced_frames
            result["whole_recording"] = self.whole_recording.to_dict()
        if self.per_vowel is not None:
            result["per_vowel"] = self.per_vowel.to_dict()
        return result

    @classmethod
    def from_dict(cls, data: dict) -> FormantResult:
        try:
            return cls._from_dict(data)
        except (KeyError, TypeError, ValueError) as exc:
            logger.warning("Invalid stored formants; treating section as unavailable: %s", exc)
            return cls()

    @classmethod
    def _from_dict(cls, data: dict) -> FormantResult:
        available_modes = set(data.get("available_modes", []))
        has_flat_aggregate = all(key in data for key in ("f1_median", "f2_median"))
        has_flat_whole = all(
            key in data for key in ("f1_median", "f2_median", "f3_median", "num_voiced_frames")
        )
        flat_aggregate = (
            FormantAggregate(
                f1_median=data["f1_median"],
                f2_median=data["f2_median"],
                f3_median=_deserialize_optional_f3(data.get("f3_median")),
            )
            if has_flat_aggregate
            else None
        )

        whole_payload = data.get("whole_recording")
        if whole_payload is not None:
            # Modern nested payload with an explicit whole-recording section.
            whole_recording = WholeRecordingFormantAnalysis.from_dict(whole_payload)
        elif has_flat_whole and ("whole_recording" in available_modes or not available_modes):
            # Legacy payload where whole-recording formants live at the top level.
            whole_recording = WholeRecordingFormantAnalysis(
                f1_median=data["f1_median"],
                f2_median=data["f2_median"],
                f3_median=data["f3_median"],
                num_voiced_frames=data["num_voiced_frames"],
                f4_median=_deserialize_optional_positive(data.get("f4_median")),
                formant_ceiling_hz=_deserialize_optional_positive(data.get("formant_ceiling_hz")),
                formant_dispersion_hz=_deserialize_optional_positive(
                    data.get("formant_dispersion_hz")
                ),
                vtl_cm=_deserialize_optional_positive(data.get("vtl_cm")),
            )
        else:
            whole_recording = None

        per_payload = data.get("per_vowel")
        if per_payload is not None:
            # Modern nested payload with an explicit per-vowel section.
            per_vowel = PerVowelFormantAnalysis.from_dict(per_payload)
        elif flat_aggregate is not None and (
            data.get("vowel_segments") or data.get("vowel_summaries")
        ):
            # Transitional compatibility payload with top-level aggregate + vowel detail.
            per_vowel = PerVowelFormantAnalysis(
                aggregate=flat_aggregate,
                vowel_segments=[VowelSegment.from_dict(s) for s in data.get("vowel_segments", [])],
                vowel_summaries=[
                    VowelClassSummary.from_dict(s) for s in data.get("vowel_summaries", [])
                ],
            )
        else:
            per_vowel = None

        return cls(
            whole_recording=whole_recording,
            per_vowel=per_vowel,
        )


@dataclass
class HarmonicityResult:
    """Harmonics-to-noise ratio (HNR) analysis results."""

    mean_hnr_db: float | None

    def to_dict(self) -> dict:
        return {"mean_hnr_db": self.mean_hnr_db}

    @classmethod
    def from_dict(cls, data: dict) -> HarmonicityResult:
        return cls(mean_hnr_db=data["mean_hnr_db"])


@dataclass
class IntensityResult:
    """Whole-recording mean intensity from Praat's uncalibrated contour."""

    mean_db: float | None = None

    def __post_init__(self) -> None:
        if self.mean_db is not None and not isfinite(self.mean_db):
            raise ValueError("mean_db must be finite when provided")

    def to_dict(self) -> dict:
        result: dict[str, object] = {}
        if self.mean_db is not None:
            result["mean_db"] = self.mean_db
        return result

    @classmethod
    def from_dict(cls, data: dict) -> IntensityResult:
        return cls(mean_db=_deserialize_optional_finite(data.get("mean_db")))


@dataclass(frozen=True)
class VoiceQualityResult:
    """Structured voice-quality metrics with preferred-metric dispatch and validation."""

    raw_h1_h2_db: float | None = None
    corrected_h1_h2_db: float | None = None
    h1_a3_db: float | None = None
    residual_h1_db: float | None = None
    cpps_db: float | None = None
    jitter_local_percent: float | None = None
    shimmer_local_percent: float | None = None
    # LTAS-derived descriptive complements; never enter preferred_value().
    alpha_ratio_db: float | None = None
    hammarberg_index_db: float | None = None
    spectral_slope_db_per_oct: float | None = None
    preferred_metric: PreferredMetricName | None = None
    raw_h1_h2_suppressed_at_high_f0: bool = False
    correction_failed: bool = False

    def __post_init__(self) -> None:
        optional_metrics = {
            "raw_h1_h2_db": self.raw_h1_h2_db,
            "corrected_h1_h2_db": self.corrected_h1_h2_db,
            "h1_a3_db": self.h1_a3_db,
            "residual_h1_db": self.residual_h1_db,
            "cpps_db": self.cpps_db,
            "jitter_local_percent": self.jitter_local_percent,
            "shimmer_local_percent": self.shimmer_local_percent,
            "alpha_ratio_db": self.alpha_ratio_db,
            "hammarberg_index_db": self.hammarberg_index_db,
            "spectral_slope_db_per_oct": self.spectral_slope_db_per_oct,
        }
        for name, value in optional_metrics.items():
            if value is not None and not isfinite(value):
                raise ValueError(f"{name} must be finite when provided")
        for name, value in {
            "jitter_local_percent": self.jitter_local_percent,
            "shimmer_local_percent": self.shimmer_local_percent,
        }.items():
            if value is not None and value < 0.0:
                raise ValueError(f"{name} must be non-negative when provided")
        if self.preferred_metric not in (None, *VALID_PREFERRED_METRICS):
            raise ValueError(
                "preferred_metric must be one of None, "
                + ", ".join(repr(m) for m in VALID_PREFERRED_METRICS)
            )
        _metric_field_map = {
            "residual_h1": self.residual_h1_db,
            "h1_a3": self.h1_a3_db,
            "corrected_h1_h2": self.corrected_h1_h2_db,
            "raw_h1_h2": self.raw_h1_h2_db,
        }
        if self.preferred_metric is not None and _metric_field_map[self.preferred_metric] is None:
            raise ValueError(
                f"preferred_metric is {self.preferred_metric!r} but that field is None"
            )
        if self.raw_h1_h2_suppressed_at_high_f0 and self.preferred_metric is not None:
            raise ValueError(
                "preferred_metric must be None when raw H1-H2 is suppressed at high F0"
            )

    def preferred_value(self) -> float | None:
        """Return the best available voice-quality metric.

        When ``raw_h1_h2_suppressed_at_high_f0`` is set, returns ``None`` even
        if backing fields are populated — the suppression takes precedence so
        callers don't surface a number the pipeline already flagged as
        unreliable above ``HIGH_F0_SUPPRESSION_HZ`` (see
        ``engine/voice_quality.py``).

        Otherwise dispatches on ``preferred_metric``, then falls back to the
        quality-ordered chain (``h1_a3_db`` →
        ``corrected_h1_h2_db`` → ``raw_h1_h2_db``) when ``preferred_metric``
        is ``None``.
        """
        if self.raw_h1_h2_suppressed_at_high_f0:
            return None
        if self.preferred_metric is not None and self.preferred_metric != "residual_h1":
            return {
                "h1_a3": self.h1_a3_db,
                "corrected_h1_h2": self.corrected_h1_h2_db,
                "raw_h1_h2": self.raw_h1_h2_db,
            }[self.preferred_metric]
        if self.h1_a3_db is not None:
            return self.h1_a3_db
        if self.corrected_h1_h2_db is not None:
            return self.corrected_h1_h2_db
        return self.raw_h1_h2_db

    def to_dict(self) -> dict:
        result: dict[str, object] = {}
        if self.raw_h1_h2_db is not None:
            result["raw_h1_h2_db"] = self.raw_h1_h2_db
        if self.corrected_h1_h2_db is not None:
            result["corrected_h1_h2_db"] = self.corrected_h1_h2_db
        if self.h1_a3_db is not None:
            result["h1_a3_db"] = self.h1_a3_db
        if self.residual_h1_db is not None:
            result["residual_h1_db"] = self.residual_h1_db
        if self.cpps_db is not None:
            result["cpps_db"] = self.cpps_db
        if self.jitter_local_percent is not None:
            result["jitter_local_percent"] = self.jitter_local_percent
        if self.shimmer_local_percent is not None:
            result["shimmer_local_percent"] = self.shimmer_local_percent
        if self.alpha_ratio_db is not None:
            result["alpha_ratio_db"] = self.alpha_ratio_db
        if self.hammarberg_index_db is not None:
            result["hammarberg_index_db"] = self.hammarberg_index_db
        if self.spectral_slope_db_per_oct is not None:
            result["spectral_slope_db_per_oct"] = self.spectral_slope_db_per_oct
        if self.preferred_metric is not None:
            result["preferred_metric"] = self.preferred_metric
        if self.raw_h1_h2_suppressed_at_high_f0:
            result["raw_h1_h2_suppressed_at_high_f0"] = True
        if self.correction_failed:
            result["correction_failed"] = True
        return result

    @classmethod
    def from_dict(cls, data: dict) -> VoiceQualityResult:
        valid_metrics = (None, *VALID_PREFERRED_METRICS)
        raw_preferred = data.get("preferred_metric")
        if raw_preferred not in valid_metrics:
            logger.warning(
                "Ignoring unrecognised preferred_metric %r during "
                "deserialization; treating as None.",
                raw_preferred,
            )
            raw_preferred = None
        preferred_metric = cast(PreferredMetricName | None, raw_preferred)

        raw_h1_h2_db = _deserialize_optional_finite(data.get("raw_h1_h2_db"))
        corrected_h1_h2_db = _deserialize_optional_finite(data.get("corrected_h1_h2_db"))
        h1_a3_db = _deserialize_optional_finite(data.get("h1_a3_db"))
        residual_h1_db = _deserialize_optional_finite(data.get("residual_h1_db"))
        cpps_db = _deserialize_optional_finite(data.get("cpps_db"))
        jitter_local_percent = _deserialize_optional_finite(data.get("jitter_local_percent"))
        shimmer_local_percent = _deserialize_optional_finite(data.get("shimmer_local_percent"))
        alpha_ratio_db = _deserialize_optional_finite(data.get("alpha_ratio_db"))
        hammarberg_index_db = _deserialize_optional_finite(data.get("hammarberg_index_db"))
        spectral_slope_db_per_oct = _deserialize_optional_finite(
            data.get("spectral_slope_db_per_oct")
        )
        raw_h1_h2_suppressed_at_high_f0 = bool(data.get("raw_h1_h2_suppressed_at_high_f0", False))
        correction_failed = bool(data.get("correction_failed", False))

        if preferred_metric is not None:
            backing = {
                "residual_h1": residual_h1_db,
                "h1_a3": h1_a3_db,
                "corrected_h1_h2": corrected_h1_h2_db,
                "raw_h1_h2": raw_h1_h2_db,
            }[preferred_metric]
            if backing is None:
                logger.warning(
                    "preferred_metric %r has no backing value after "
                    "deserialization; treating as None.",
                    preferred_metric,
                )
                preferred_metric = None

        if raw_h1_h2_suppressed_at_high_f0 and preferred_metric is not None:
            # Mirror the __post_init__ cross-check as a degradation instead of
            # a crash so a single corrupt legacy entry cannot take down
            # `history` or `compare`. Matches the style of the
            # `valid_metrics` and "no backing value" handlers above.
            logger.warning(
                "Ignoring preferred_metric %r because "
                "raw_h1_h2_suppressed_at_high_f0 is True; suppression wins.",
                preferred_metric,
            )
            preferred_metric = None

        return cls(
            raw_h1_h2_db=raw_h1_h2_db,
            corrected_h1_h2_db=corrected_h1_h2_db,
            h1_a3_db=h1_a3_db,
            residual_h1_db=residual_h1_db,
            cpps_db=cpps_db,
            jitter_local_percent=jitter_local_percent,
            shimmer_local_percent=shimmer_local_percent,
            alpha_ratio_db=alpha_ratio_db,
            hammarberg_index_db=hammarberg_index_db,
            spectral_slope_db_per_oct=spectral_slope_db_per_oct,
            preferred_metric=preferred_metric,
            raw_h1_h2_suppressed_at_high_f0=raw_h1_h2_suppressed_at_high_f0,
            correction_failed=correction_failed,
        )


@dataclass(frozen=True)
class SibilantResult:
    """Heuristic sibilant-like fricative spectral moments.

    Values are descriptive only. The default method comes from an energy-based
    detector; optional word/phone-gated methods still use the same acoustic
    detector inside narrower timing windows. Renderers should surface the
    method and confidence metadata instead of treating the measurements as
    classified targets.
    """

    center_of_gravity_hz: float
    spread_hz: float
    skewness: float
    kurtosis: float
    segment_count: int
    total_duration_s: float
    method: SibilantMethodName = "energy"

    def __post_init__(self) -> None:
        positive_metrics = {
            "center_of_gravity_hz": self.center_of_gravity_hz,
            "spread_hz": self.spread_hz,
            "total_duration_s": self.total_duration_s,
        }
        for name, value in positive_metrics.items():
            if not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive, got {value!r}")
        finite_metrics = {
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
        }
        for name, value in finite_metrics.items():
            if not isfinite(value):
                raise ValueError(f"{name} must be finite, got {value!r}")
        if self.segment_count <= 0:
            raise ValueError(f"segment_count must be positive, got {self.segment_count!r}")
        if self.method not in VALID_SIBILANT_METHODS:
            raise ValueError(
                "method must be one of " + ", ".join(repr(m) for m in VALID_SIBILANT_METHODS)
            )

    def to_dict(self) -> dict:
        return {
            "center_of_gravity_hz": self.center_of_gravity_hz,
            "spread_hz": self.spread_hz,
            "skewness": self.skewness,
            "kurtosis": self.kurtosis,
            "segment_count": self.segment_count,
            "total_duration_s": self.total_duration_s,
            "method": self.method,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SibilantResult | None:
        """Rehydrate; degrade to ``None`` on malformed payloads."""
        try:
            segment_count = int(data.get("segment_count", 0))
            method = data.get("method", "energy")
            if method not in VALID_SIBILANT_METHODS:
                logger.warning(
                    "Ignoring unrecognised SibilantResult method %r; dropping record.",
                    method,
                )
                return None
            return cls(
                center_of_gravity_hz=float(data["center_of_gravity_hz"]),
                spread_hz=float(data["spread_hz"]),
                skewness=float(data["skewness"]),
                kurtosis=float(data["kurtosis"]),
                segment_count=segment_count,
                total_duration_s=float(data["total_duration_s"]),
                method=method,
            )
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "Ignoring malformed SibilantResult payload; dropping record.",
                exc_info=True,
            )
            return None


@dataclass(frozen=True)
class VoiceQualityPerceptionResult:
    """PVQD-validated CAPE-V voice-quality perception predictions."""

    severity: float
    roughness: float
    breathiness: float
    strain: float
    uncertainty_mae: float
    model_name: str
    model_version: str
    evidence_status: str = "externally_validated"

    def __post_init__(self) -> None:
        for name, value in {
            "severity": self.severity,
            "roughness": self.roughness,
            "breathiness": self.breathiness,
            "strain": self.strain,
            "uncertainty_mae": self.uncertainty_mae,
        }.items():
            if not isfinite(value):
                raise ValueError(f"{name} must be finite")
        if self.uncertainty_mae < 0.0:
            raise ValueError("uncertainty_mae must be non-negative")
        if not self.model_name:
            raise ValueError("model_name must be non-empty")
        if not self.model_version:
            raise ValueError("model_version must be non-empty")
        if self.evidence_status not in {"externally_validated", "experimental", "descriptive"}:
            raise ValueError("unsupported voice-quality perception evidence_status")

    def to_dict(self) -> dict:
        return {
            "severity": self.severity,
            "roughness": self.roughness,
            "breathiness": self.breathiness,
            "strain": self.strain,
            "uncertainty_mae": self.uncertainty_mae,
            "model_name": self.model_name,
            "model_version": self.model_version,
            "evidence_status": self.evidence_status,
            "validation_boundary": (
                "PVQD CAPE-V voice-quality ratings only; not perceived gender, "
                "clinical diagnosis, or treatment outcome validation."
            ),
        }

    @classmethod
    def from_dict(cls, data: dict) -> VoiceQualityPerceptionResult | None:
        try:
            return cls(
                severity=float(data["severity"]),
                roughness=float(data["roughness"]),
                breathiness=float(data["breathiness"]),
                strain=float(data["strain"]),
                uncertainty_mae=float(data["uncertainty_mae"]),
                model_name=str(data["model_name"]),
                model_version=str(data["model_version"]),
                evidence_status=str(data.get("evidence_status", "externally_validated")),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "Ignoring malformed VoiceQualityPerceptionResult payload; dropping record.",
                exc_info=True,
            )
            return None


@dataclass(frozen=True)
class MetricEvidence:
    """Per-metric confidence and rationale for UI surfacing.

    Parallel to (not a replacement for) ``measurement_warnings``. The
    warnings list is a flat, human-readable string set; this record is
    the structured per-metric equivalent that lets the UI (CLI badges,
    HTML report, web payload) mark individual tiles as degraded and
    cite why.

    ``confidence`` is a four-level ordinal:
        high        — no known caveat
        moderate    — minor caveat; value still usable
        low         — value present but flagged for user caution
        unavailable — value missing / could not be computed
    ``reasons`` are short token codes (e.g. ``"low_snr"``) meant to be
    mapped to display strings by the renderer; they are not prose.
    """

    confidence: ConfidenceLevel
    # Tuple (not list) so the frozen=True contract is real: a mutable list
    # on a frozen dataclass still lets `evidence.reasons.append(...)` mutate
    # an otherwise-immutable record. `__post_init__` coerces any iterable
    # producers pass in (the engine builds a list then hands it off) so
    # callers don't need to convert explicitly.
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.confidence not in VALID_CONFIDENCE_LEVELS:
            raise ValueError(
                "confidence must be one of " + ", ".join(repr(c) for c in VALID_CONFIDENCE_LEVELS)
            )
        if not isinstance(self.reasons, tuple):
            object.__setattr__(self, "reasons", tuple(self.reasons))

    def to_dict(self) -> dict:
        return {"confidence": self.confidence, "reasons": list(self.reasons)}

    @classmethod
    def from_dict(cls, data: dict) -> MetricEvidence:
        raw_confidence = data.get("confidence")
        if raw_confidence not in VALID_CONFIDENCE_LEVELS:
            logger.warning(
                "Ignoring unrecognised MetricEvidence confidence %r; treating as 'unavailable'.",
                raw_confidence,
            )
            raw_confidence = "unavailable"
        confidence = cast(ConfidenceLevel, raw_confidence)
        raw_reasons = data.get("reasons") or []
        if not isinstance(raw_reasons, list):
            logger.warning(
                "MetricEvidence reasons payload is %s, not list; ignoring.",
                type(raw_reasons).__name__,
            )
            raw_reasons = []
        reasons = tuple(str(r) for r in raw_reasons if isinstance(r, (str, int, float)))
        return cls(confidence=confidence, reasons=reasons)


@dataclass(frozen=True)
class F0TiltCoherence:
    """F0/spectral-tilt position coherence.

    Compares the position of median F0 within the active profile's pitch
    bands against the position of spectral tilt (corrected H1*-H2*,
    falling back to raw H1-H2) within the spectral_tilt bands. Each
    position is linear, from 0 at the bottom of the masculine band to 1 at
    the top of the feminine band, clamped to 0-1. The score is 1 minus the
    gap between the two positions; the classification labels
    (matched/neutral/divergent) describe whether the two cues sit at
    similar positions within the active bands. Both apply under every
    built-in profile today.

    The whole record is omitted from ``AnalysisResult`` (set to ``None``)
    when either input is missing — there is no "insufficient data" state
    inside this dataclass. Per-metric caveats ride on
    ``metric_evidence["f0_tilt_coherence"]`` instead of a sibling field
    here.
    """

    score: float
    classification: F0TiltCoherenceClass

    def __post_init__(self) -> None:
        if not 0.0 <= self.score <= 1.0:
            raise ValueError(f"score must be between 0.0 and 1.0, got {self.score!r}")
        if self.classification not in VALID_F0_TILT_COHERENCE_CLASSES:
            raise ValueError(
                "classification must be one of "
                + ", ".join(repr(c) for c in VALID_F0_TILT_COHERENCE_CLASSES)
            )

    def to_dict(self) -> dict:
        return {
            "score": self.score,
            "classification": self.classification,
        }

    @classmethod
    def from_dict(cls, data: dict) -> F0TiltCoherence | None:
        """Rehydrate; degrade to ``None`` on malformed payload.

        A corrupt history entry must not sink the rest of the result
        render, so unknown scores / classifications log a warning and
        drop only this record.
        """
        raw_score = data.get("score")
        if not isinstance(raw_score, (int, float, str)):
            logger.warning(
                "Ignoring malformed F0TiltCoherence score %r; dropping record.",
                raw_score,
            )
            return None
        try:
            score = float(raw_score)
        except ValueError:
            logger.warning(
                "Ignoring malformed F0TiltCoherence score %r; dropping record.",
                raw_score,
            )
            return None
        if not 0.0 <= score <= 1.0:
            logger.warning(
                "F0TiltCoherence score %r out of range; dropping record.",
                score,
            )
            return None
        raw_classification = data.get("classification")
        if raw_classification not in VALID_F0_TILT_COHERENCE_CLASSES:
            logger.warning(
                "Ignoring unrecognised F0TiltCoherence classification %r; dropping record.",
                raw_classification,
            )
            return None
        classification = cast(F0TiltCoherenceClass, raw_classification)
        return cls(score=score, classification=classification)


@dataclass(frozen=True)
class SpeakerSimilarityResult:
    """Cosine similarity between the current recording and an enrolled reference.

    Descriptive only. This is not speaker verification, not a judgement of
    the person, and not a substitute for acoustic measures. The reference is
    user-supplied; no default references ship with the project.

    ``cosine_similarity`` is bounded to ``[-1, 1]`` by the dot product of two
    L2-normalised embeddings. The pair of model name/version fields lets the
    UI (and future integrity checks) surface when the live recording and the
    stored enrollment were computed under different embedding models — a
    comparison across models is not meaningful and the analyzer treats it as
    ``unavailable`` via an ``embedding_model_mismatch`` evidence reason.
    """

    cosine_similarity: float
    reference_name: str
    embedding_model_name: str
    embedding_model_version: str
    reference_model_name: str
    reference_model_version: str

    def __post_init__(self) -> None:
        if not isfinite(self.cosine_similarity):
            raise ValueError(f"cosine_similarity must be finite, got {self.cosine_similarity!r}")
        if not -1.0 <= self.cosine_similarity <= 1.0:
            raise ValueError(
                f"cosine_similarity must be between -1.0 and 1.0, got {self.cosine_similarity!r}"
            )
        string_fields = {
            "reference_name": self.reference_name,
            "embedding_model_name": self.embedding_model_name,
            "embedding_model_version": self.embedding_model_version,
            "reference_model_name": self.reference_model_name,
            "reference_model_version": self.reference_model_version,
        }
        for name, value in string_fields.items():
            if not isinstance(value, str) or not value:
                raise ValueError(f"{name} must be a non-empty string, got {value!r}")

    def to_dict(self) -> dict:
        return {
            "cosine_similarity": self.cosine_similarity,
            "reference_name": self.reference_name,
            "embedding_model_name": self.embedding_model_name,
            "embedding_model_version": self.embedding_model_version,
            "reference_model_name": self.reference_model_name,
            "reference_model_version": self.reference_model_version,
        }

    @classmethod
    def from_dict(cls, data: dict) -> SpeakerSimilarityResult | None:
        """Rehydrate; degrade to ``None`` on malformed payloads."""
        try:
            return cls(
                cosine_similarity=float(data["cosine_similarity"]),
                reference_name=str(data["reference_name"]),
                embedding_model_name=str(data["embedding_model_name"]),
                embedding_model_version=str(data["embedding_model_version"]),
                reference_model_name=str(data["reference_model_name"]),
                reference_model_version=str(data["reference_model_version"]),
            )
        except (KeyError, TypeError, ValueError):
            logger.warning(
                "Ignoring malformed SpeakerSimilarityResult payload; dropping record.",
                exc_info=True,
            )
            return None


@dataclass
class AnalysisResult:
    """Complete analysis result for a single audio recording."""

    audio_info: AudioInfo
    pitch: PitchResult
    formants: FormantResult
    harmonicity: HarmonicityResult
    intensity: IntensityResult | None = None
    voice_quality: VoiceQualityResult | None = None
    sibilants: SibilantResult | None = None
    voice_quality_perception: VoiceQualityPerceptionResult | None = None
    speaker_similarity: SpeakerSimilarityResult | None = None
    measurement_warnings: list[str] = field(default_factory=list)
    # Structured per-metric confidence — parallel to
    # ``measurement_warnings``, keyed by metric name (``"pitch"``,
    # ``"resonance"``, ``"voice_quality"``, ...). Populated by the
    # engine via ``_build_metric_evidence``. Optional / default-empty
    # so legacy payloads without this field deserialize cleanly.
    metric_evidence: dict[str, MetricEvidence] = field(default_factory=dict)
    # Goal profile (`vocal_analyzer.models.profiles`) the renderer
    # should overlay on this result. Stored on the result so saved
    # analyses re-render with the same overlay they were taken under.
    # Defaults to the canonical default; legacy payloads without the
    # field rehydrate with the default. ``from_dict`` degrades unknown
    # keys to the default rather than raising so a renamed/removed
    # profile in stored history does not crash downstream rendering.
    analysis_method_version: str | dict[str, str] = "1"
    goal_profile: str = DEFAULT_PROFILE_KEY
    f0_tilt_coherence: F0TiltCoherence | None = None
    spectral_tilt: float | None = None
    # In-process sidecar used to gate downstream per-word / timeline formant
    # extraction to voiced frames. Intentionally NOT serialized by to_dict
    # (would balloon stored JSON) and always None after from_dict. Only
    # valid on the live analyzer output; do not depend on it surviving a
    # round trip through storage.
    voiced_times: np.ndarray | None = field(default=None, repr=False, compare=False)
    timestamp: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def __post_init__(self) -> None:
        if self.spectral_tilt is not None and not isfinite(self.spectral_tilt):
            raise ValueError("spectral_tilt must be finite when provided")
        if self.voice_quality is not None:
            if self.voice_quality.raw_h1_h2_suppressed_at_high_f0:
                # Suppressed raw H1-H2 must not leak into the legacy field.
                self.spectral_tilt = None
            elif self.voice_quality.raw_h1_h2_db is None and self.spectral_tilt is not None:
                logger.debug(
                    "Backfilling voice_quality.raw_h1_h2_db from spectral_tilt=%.2f.",
                    self.spectral_tilt,
                )
                self.voice_quality = replace(
                    self.voice_quality,
                    raw_h1_h2_db=self.spectral_tilt,
                    preferred_metric=self.voice_quality.preferred_metric
                    if self.voice_quality.preferred_metric is not None
                    else "raw_h1_h2",
                )
            elif self.spectral_tilt is None:
                logger.debug(
                    "Backfilling spectral_tilt from voice_quality.raw_h1_h2_db.",
                )
                self.spectral_tilt = self.voice_quality.raw_h1_h2_db

    def to_dict(self) -> dict:
        result: dict[str, object] = {
            "audio_info": self.audio_info.to_dict(),
            "pitch": self.pitch.to_dict(),
            "formants": self.formants.to_dict(),
            "harmonicity": self.harmonicity.to_dict(),
            "timestamp": self.timestamp,
            "analysis_method_version": self.analysis_method_version,
        }
        if self.intensity is not None:
            result["intensity"] = self.intensity.to_dict()
        if self.voice_quality is not None:
            result["voice_quality"] = self.voice_quality.to_dict()
        if self.sibilants is not None:
            result["sibilants"] = self.sibilants.to_dict()
        if self.voice_quality_perception is not None:
            result["voice_quality_perception"] = self.voice_quality_perception.to_dict()
        if self.speaker_similarity is not None:
            result["speaker_similarity"] = self.speaker_similarity.to_dict()
        if self.measurement_warnings:
            result["measurement_warnings"] = list(self.measurement_warnings)
        if self.metric_evidence:
            result["metric_evidence"] = {
                name: evidence.to_dict() for name, evidence in self.metric_evidence.items()
            }
        if self.goal_profile != DEFAULT_PROFILE_KEY:
            result["goal_profile"] = self.goal_profile
        if self.f0_tilt_coherence is not None:
            result["f0_tilt_coherence"] = self.f0_tilt_coherence.to_dict()
        if self.spectral_tilt is not None:
            result["spectral_tilt"] = self.spectral_tilt
        return result

    @classmethod
    def from_dict(cls, data: dict) -> AnalysisResult:
        voice_quality_payload = data.get("voice_quality")
        if voice_quality_payload is not None and not isinstance(voice_quality_payload, dict):
            logger.warning(
                "voice_quality payload is %s, not dict; ignoring.",
                type(voice_quality_payload).__name__,
            )
        voice_quality = (
            VoiceQualityResult.from_dict(voice_quality_payload)
            if isinstance(voice_quality_payload, dict)
            else None
        )
        intensity_payload = data.get("intensity")
        if intensity_payload is not None and not isinstance(intensity_payload, dict):
            logger.warning(
                "intensity payload is %s, not dict; ignoring.",
                type(intensity_payload).__name__,
            )
        intensity = (
            IntensityResult.from_dict(intensity_payload)
            if isinstance(intensity_payload, dict)
            else None
        )
        sibilants_payload = data.get("sibilants")
        if sibilants_payload is not None and not isinstance(sibilants_payload, dict):
            logger.warning(
                "sibilants payload is %s, not dict; ignoring.",
                type(sibilants_payload).__name__,
            )
        sibilants = (
            SibilantResult.from_dict(sibilants_payload)
            if isinstance(sibilants_payload, dict)
            else None
        )
        voice_quality_perception_payload = data.get("voice_quality_perception")
        if voice_quality_perception_payload is not None and not isinstance(
            voice_quality_perception_payload, dict
        ):
            logger.warning(
                "voice_quality_perception payload is %s, not dict; ignoring.",
                type(voice_quality_perception_payload).__name__,
            )
        voice_quality_perception = (
            VoiceQualityPerceptionResult.from_dict(voice_quality_perception_payload)
            if isinstance(voice_quality_perception_payload, dict)
            else None
        )
        speaker_similarity_payload = data.get("speaker_similarity")
        if speaker_similarity_payload is not None and not isinstance(
            speaker_similarity_payload, dict
        ):
            logger.warning(
                "speaker_similarity payload is %s, not dict; ignoring.",
                type(speaker_similarity_payload).__name__,
            )
        speaker_similarity = (
            SpeakerSimilarityResult.from_dict(speaker_similarity_payload)
            if isinstance(speaker_similarity_payload, dict)
            else None
        )
        spectral_tilt = _deserialize_optional_finite(data.get("spectral_tilt"))
        if voice_quality is None and spectral_tilt is not None:
            # Import locally to avoid a circular dependency with the engine
            # layer. This legacy rehydration path converts a bare
            # `spectral_tilt` payload (produced before VoiceQualityResult
            # existed) into a VoiceQualityResult, but must honour the high-F0
            # suppression rule: at pitch > HIGH_F0_SUPPRESSION_HZ the raw H1-H2
            # is no longer trustworthy, so promoting it to preferred_metric
            # would silently re-introduce the suppression-bypass bug.
            from vocal_analyzer.engine.voice_quality import HIGH_F0_SUPPRESSION_HZ

            pitch_payload = data.get("pitch") or {}
            legacy_median = pitch_payload.get("median") if isinstance(pitch_payload, dict) else None
            if (
                isinstance(legacy_median, (int, float))
                and isfinite(float(legacy_median))
                and float(legacy_median) > HIGH_F0_SUPPRESSION_HZ
            ):
                logger.warning(
                    "Legacy spectral_tilt=%s at median F0=%s Hz exceeds the "
                    "high-F0 suppression threshold; not promoting to "
                    "preferred_metric.",
                    spectral_tilt,
                    legacy_median,
                )
                voice_quality = VoiceQualityResult(
                    raw_h1_h2_db=spectral_tilt,
                    raw_h1_h2_suppressed_at_high_f0=True,
                )
            else:
                voice_quality = VoiceQualityResult(
                    raw_h1_h2_db=spectral_tilt, preferred_metric="raw_h1_h2"
                )
        metric_evidence_payload = data.get("metric_evidence") or {}
        if not isinstance(metric_evidence_payload, dict):
            logger.warning(
                "metric_evidence payload is %s, not dict; ignoring.",
                type(metric_evidence_payload).__name__,
            )
            metric_evidence_payload = {}
        metric_evidence: dict[str, MetricEvidence] = {}
        for name, value in metric_evidence_payload.items():
            if not isinstance(value, dict):
                logger.warning(
                    "metric_evidence[%r] payload is %s, not dict; skipping.",
                    name,
                    type(value).__name__,
                )
                continue
            metric_evidence[str(name)] = MetricEvidence.from_dict(value)
        raw_profile = data.get("goal_profile", DEFAULT_PROFILE_KEY)
        if raw_profile not in BUILTIN_PROFILES:
            logger.warning(
                "Unknown goal_profile %r in stored payload; falling back to %r.",
                raw_profile,
                DEFAULT_PROFILE_KEY,
            )
            raw_profile = DEFAULT_PROFILE_KEY
        coherence_payload = data.get("f0_tilt_coherence")
        f0_tilt_coherence: F0TiltCoherence | None = None
        if isinstance(coherence_payload, dict):
            f0_tilt_coherence = F0TiltCoherence.from_dict(coherence_payload)
        elif coherence_payload is not None:
            logger.warning(
                "f0_tilt_coherence payload is %s, not dict; ignoring.",
                type(coherence_payload).__name__,
            )
        return cls(
            audio_info=AudioInfo.from_dict(data["audio_info"]),
            pitch=PitchResult.from_dict(data["pitch"]),
            formants=FormantResult.from_dict(data["formants"]),
            harmonicity=HarmonicityResult.from_dict(data["harmonicity"]),
            intensity=intensity,
            voice_quality=voice_quality,
            sibilants=sibilants,
            voice_quality_perception=voice_quality_perception,
            speaker_similarity=speaker_similarity,
            measurement_warnings=list(data.get("measurement_warnings", [])),
            metric_evidence=metric_evidence,
            goal_profile=raw_profile,
            analysis_method_version=data.get("analysis_method_version", "1"),
            f0_tilt_coherence=f0_tilt_coherence,
            spectral_tilt=spectral_tilt,
            timestamp=data["timestamp"],
        )
