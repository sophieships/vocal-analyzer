"""Deterministic acoustic feature export for perceptual models."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, nan
from typing import Final

import numpy as np
import numpy.typing as npt

from vocal_analyzer.models.results import AnalysisResult

FEATURE_SCHEMA_VERSION: Final = "perception-feature-vector-v3"

# Counts enter as rates per second of recording. PVQD recordings last 4-71 s
# and app takes several minutes, so a raw count puts a long take far outside
# the training range and a linear model extrapolates to the 0-100 limits.
FEATURE_NAMES: Final[tuple[str, ...]] = (
    "pitch_mean_hz",
    "pitch_median_hz",
    "pitch_min_hz",
    "pitch_max_hz",
    "pitch_std_hz",
    "pitch_range_hz",
    "pitch_percent_voiced",
    "pitch_std_semitones",
    "pitch_p5_hz",
    "pitch_p25_hz",
    "pitch_p75_hz",
    "pitch_p95_hz",
    "pitch_iqr_hz",
    "pitch_dynamism_quotient",
    "hnr_mean_db",
    "voice_raw_h1_h2_db",
    "voice_corrected_h1_h2_db",
    "voice_h1_a3_db",
    "voice_cpps_db",
    "voice_jitter_local_percent",
    "voice_shimmer_local_percent",
    "voice_alpha_ratio_db",
    "voice_hammarberg_index_db",
    "voice_spectral_slope_db_per_oct",
    "whole_f1_median_hz",
    "whole_f2_median_hz",
    "whole_f3_median_hz",
    "whole_f4_median_hz",
    "whole_formant_dispersion_hz",
    "whole_vtl_cm",
    "whole_voiced_frames_per_second",
    "per_vowel_f1_median_hz",
    "per_vowel_f2_median_hz",
    "per_vowel_f3_median_hz",
    "per_vowel_segments_per_second",
    "per_vowel_class_count",
    "per_vowel_mean_stability",
    "ltas_alpha_minus_hammarberg_db",
)

# Every feature in FEATURE_NAMES maps to the upstream measurement method path(s)
# checked against ``engine/method_versions.py``. A model trained on these
# features declares the exact versions it saw, and runtime prediction refuses
# results measured differently — including pitch, HNR, CPPS, jitter, shimmer,
# raw H1-H2, and LTAS, whose unrecorded baseline version is ``"1"``.
# Use the nested whole-recording paths. In per-vowel mode the flat aliases
# describe a different aggregate and the whole-recording inputs are imputed.
FEATURE_TO_METHOD_FIELDS: Final[dict[str, tuple[str, ...]]] = {
    "pitch_mean_hz": ("pitch.mean",),
    "pitch_median_hz": ("pitch.median",),
    "pitch_min_hz": ("pitch.min",),
    "pitch_max_hz": ("pitch.max",),
    "pitch_std_hz": ("pitch.std_dev",),
    "pitch_range_hz": ("pitch.min", "pitch.max"),
    "pitch_percent_voiced": ("pitch.percentage_voiced",),
    "pitch_std_semitones": ("pitch.std_dev_semitones",),
    "pitch_p5_hz": ("pitch.p5_hz",),
    "pitch_p25_hz": ("pitch.p25_hz",),
    "pitch_p75_hz": ("pitch.p75_hz",),
    "pitch_p95_hz": ("pitch.p95_hz",),
    "pitch_iqr_hz": ("pitch.iqr_hz",),
    "pitch_dynamism_quotient": ("pitch.pitch_dynamism_quotient",),
    "hnr_mean_db": ("harmonicity.mean_hnr_db",),
    "voice_raw_h1_h2_db": ("voice_quality.raw_h1_h2_db",),
    "voice_corrected_h1_h2_db": ("voice_quality.corrected_h1_h2_db",),
    "voice_h1_a3_db": ("voice_quality.h1_a3_db",),
    "voice_cpps_db": ("voice_quality.cpps_db",),
    "voice_jitter_local_percent": ("voice_quality.jitter_local_percent",),
    "voice_shimmer_local_percent": ("voice_quality.shimmer_local_percent",),
    "voice_alpha_ratio_db": ("voice_quality.alpha_ratio_db",),
    "voice_hammarberg_index_db": ("voice_quality.hammarberg_index_db",),
    "voice_spectral_slope_db_per_oct": ("voice_quality.spectral_slope_db_per_oct",),
    "whole_f1_median_hz": ("formants.whole_recording.f1_median",),
    "whole_f2_median_hz": ("formants.whole_recording.f2_median",),
    "whole_f3_median_hz": ("formants.whole_recording.f3_median",),
    "whole_f4_median_hz": ("formants.whole_recording.f4_median",),
    "whole_formant_dispersion_hz": ("formants.whole_recording.formant_dispersion_hz",),
    "whole_vtl_cm": ("formants.whole_recording.vtl_cm",),
    "whole_voiced_frames_per_second": (
        "formants.whole_recording.num_voiced_frames",
        "audio_info.duration_seconds",
    ),
    "per_vowel_f1_median_hz": ("formants.per_vowel.aggregate.f1_median",),
    "per_vowel_f2_median_hz": ("formants.per_vowel.aggregate.f2_median",),
    "per_vowel_f3_median_hz": ("formants.per_vowel.aggregate.f3_median",),
    "per_vowel_segments_per_second": (
        "formants.per_vowel.evidence.segment_count",
        "audio_info.duration_seconds",
    ),
    "per_vowel_class_count": ("formants.per_vowel.evidence.vowel_class_count",),
    "per_vowel_mean_stability": ("formants.per_vowel.evidence.mean_stability",),
    "ltas_alpha_minus_hammarberg_db": (
        "voice_quality.alpha_ratio_db",
        "voice_quality.hammarberg_index_db",
    ),
}
assert tuple(FEATURE_TO_METHOD_FIELDS) == FEATURE_NAMES, (
    "Every perception feature in FEATURE_NAMES must declare its upstream method version field(s)."
)
FEATURE_METHOD_FIELDS: Final[tuple[str, ...]] = tuple(
    dict.fromkeys(field for fields in FEATURE_TO_METHOD_FIELDS.values() for field in fields)
)


@dataclass(frozen=True)
class FeatureVector:
    """One ordered acoustic feature vector exported from an ``AnalysisResult``."""

    names: tuple[str, ...]
    values: tuple[float, ...]
    schema_version: str = FEATURE_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != FEATURE_SCHEMA_VERSION:
            raise ValueError(f"Unsupported feature schema {self.schema_version!r}")
        if self.names != FEATURE_NAMES:
            raise ValueError("FeatureVector names must match FEATURE_NAMES")
        if len(self.values) != len(self.names):
            raise ValueError("FeatureVector values length must match names length")

    def as_array(self) -> npt.NDArray[np.float64]:
        """Return the vector as a float64 numpy array."""
        return np.asarray(self.values, dtype=np.float64)

    def to_dict(self) -> dict[str, object]:
        """Serialize the vector with its schema and ordered names."""
        return {
            "schema_version": self.schema_version,
            "names": list(self.names),
            "values": list(self.values),
        }

    @classmethod
    def from_dict(cls, data: dict[str, object]) -> FeatureVector:
        """Deserialize a feature vector produced by :meth:`to_dict`."""
        raw_names = data.get("names")
        raw_values = data.get("values")
        if not isinstance(raw_names, list) or not isinstance(raw_values, list):
            raise ValueError("FeatureVector payload requires list names and values")
        names = tuple(str(name) for name in raw_names)
        values = tuple(_coerce_feature_value(value) for value in raw_values)
        return cls(
            names=names,
            values=values,
            schema_version=str(data.get("schema_version", FEATURE_SCHEMA_VERSION)),
        )


def _feature_value(value: float | int | None) -> float:
    if value is None:
        return nan
    coerced = float(value)
    return coerced if isfinite(coerced) else nan


def _coerce_feature_value(value: object) -> float:
    if isinstance(value, str) and value.lower() == "nan":
        return nan
    if value is None:
        return nan
    # bool is an int subclass; acoustic features are numeric, so reject booleans
    # rather than silently coercing them to 0.0/1.0.
    if isinstance(value, bool):
        raise ValueError(f"Unsupported feature value {value!r}")
    if isinstance(value, (int, float)):
        return _feature_value(value)
    raise ValueError(f"Unsupported feature value {value!r}")


def _vowel_evidence_value(result: AnalysisResult, field_name: str) -> float:
    per_vowel = result.formants.per_vowel
    if per_vowel is None or per_vowel.evidence is None:
        return nan
    return _feature_value(getattr(per_vowel.evidence, field_name))


def _per_second(count: float, result: AnalysisResult) -> float:
    duration = result.audio_info.duration_seconds
    return count / duration if duration > 0 else nan


def export_feature_vector(result: AnalysisResult) -> FeatureVector:
    """Export a stable, ordered acoustic feature vector from an analysis result."""
    voice_quality = result.voice_quality
    whole = result.formants.whole_recording
    per_vowel = result.formants.per_vowel
    per_aggregate = per_vowel.aggregate if per_vowel is not None else None
    raw_h1_h2 = (
        voice_quality.raw_h1_h2_db
        if voice_quality is not None and not voice_quality.raw_h1_h2_suppressed_at_high_f0
        else None
    )
    alpha = voice_quality.alpha_ratio_db if voice_quality is not None else None
    hammarberg = voice_quality.hammarberg_index_db if voice_quality is not None else None
    alpha_minus_hammarberg = (
        alpha - hammarberg if alpha is not None and hammarberg is not None else None
    )
    # The pitch summary uses zero sentinels when the decoder finds no voiced frame.
    voiced = result.pitch.median > 0
    values = (
        result.pitch.mean if voiced else None,
        result.pitch.median if voiced else None,
        result.pitch.min if voiced else None,
        result.pitch.max if voiced else None,
        result.pitch.std_dev if voiced else None,
        # The published model was trained on the span between the pitch extrema.
        round(result.pitch.max - result.pitch.min, 1) if voiced else None,
        result.pitch.percentage_voiced,
        result.pitch.std_dev_semitones,
        result.pitch.p5_hz,
        result.pitch.p25_hz,
        result.pitch.p75_hz,
        result.pitch.p95_hz,
        result.pitch.iqr_hz,
        result.pitch.pitch_dynamism_quotient,
        result.harmonicity.mean_hnr_db,
        raw_h1_h2,
        voice_quality.corrected_h1_h2_db if voice_quality is not None else None,
        voice_quality.h1_a3_db if voice_quality is not None else None,
        voice_quality.cpps_db if voice_quality is not None else None,
        voice_quality.jitter_local_percent if voice_quality is not None else None,
        voice_quality.shimmer_local_percent if voice_quality is not None else None,
        alpha,
        hammarberg,
        voice_quality.spectral_slope_db_per_oct if voice_quality is not None else None,
        whole.f1_median if whole is not None else None,
        whole.f2_median if whole is not None else None,
        whole.f3_median if whole is not None else None,
        whole.f4_median if whole is not None else None,
        whole.formant_dispersion_hz if whole is not None else None,
        whole.vtl_cm if whole is not None else None,
        _per_second(whole.num_voiced_frames, result) if whole is not None else None,
        per_aggregate.f1_median if per_aggregate is not None else None,
        per_aggregate.f2_median if per_aggregate is not None else None,
        per_aggregate.f3_median if per_aggregate is not None else None,
        _per_second(_vowel_evidence_value(result, "segment_count"), result),
        _vowel_evidence_value(result, "vowel_class_count"),
        _vowel_evidence_value(result, "mean_stability"),
        alpha_minus_hammarberg,
    )
    return FeatureVector(
        names=FEATURE_NAMES,
        values=tuple(_feature_value(value) for value in values),
    )
