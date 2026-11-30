"""Payloads embedded in benchmark result rows: corpus-entry metadata and the analysis."""

from __future__ import annotations

from typing import NotRequired, TypedDict

from vocal_analyzer.models.results import PreferredMetricName, VowelClassName


class CorpusEntryMetadata(TypedDict):
    """Metadata copied from one corpus manifest entry into a result row."""

    entry_id: str
    dataset: str  # noqa: V107
    archive_key: str  # noqa: V107
    source_name: str  # noqa: V107
    speaker_id: str  # noqa: V107
    language: str
    bucket: str
    expected_stressor: str  # noqa: V107
    tags: list[str]
    relation_group: str | None
    relation_role: str | None
    license_note: str | None  # noqa: V107
    stage: NotRequired[str | None]
    speaker_profile_id: NotRequired[str | None]  # noqa: V107
    recording_conditions: NotRequired[dict[str, object] | None]  # noqa: V107
    expected_values: NotRequired[dict[str, object] | None]
    reference_source: NotRequired[dict[str, object] | None]
    comparator_metadata: NotRequired[dict[str, object] | None]
    expected_warnings: NotRequired[frozenset[str]]  # noqa: V107


class AudioInfoPayload(TypedDict):
    """Serialized audio metadata embedded in a benchmark result row."""

    duration_seconds: float
    sample_rate: int
    num_channels: int
    file_path: str
    recording_date: str | None
    # SNR is optional informational metadata. It is stripped from
    # exact-stability comparisons because the percentile-based estimator is
    # sensitive to per-frame quantization noise.
    estimated_snr_db: NotRequired[float]


class PitchPayload(TypedDict):
    """Serialized pitch payload embedded in a benchmark result row."""

    mean: float
    median: float
    min: float
    max: float
    std_dev: float
    range: float
    percentage_voiced: float
    std_dev_semitones: NotRequired[float]


class PitchReferencePayload(TypedDict):
    """Serialized pitch metrics of the analyzer against a corpus reference track."""

    method: str
    time_step_s: float  # noqa: V107
    gross_pitch_error_threshold: float  # noqa: V107
    alignment: str
    effective_floor_hz: float
    effective_ceiling_hz: float
    metrics: dict[str, float | int]


class FormantAggregatePayload(TypedDict):
    """Serialized three-formant aggregate payload."""

    f1_median: float
    f2_median: float
    f3_median: float | None


class WholeRecordingFormantPayload(TypedDict):
    """Serialized whole-recording formant payload."""

    f1_median: float
    f2_median: float
    f3_median: float
    num_voiced_frames: int
    f4_median: NotRequired[float]
    formant_ceiling_hz: NotRequired[float]
    formant_dispersion_hz: NotRequired[float]
    vtl_cm: NotRequired[float]


class VowelSegmentPayload(TypedDict):
    """Serialized per-segment vowel payload."""

    start_time: float
    end_time: float
    duration: float
    f1: float
    f2: float
    f3: float | None
    stability_score: float
    vowel_class: VowelClassName


class VowelClassSummaryPayload(TypedDict):
    """Serialized per-class vowel aggregate payload."""

    vowel_class: VowelClassName
    count: int
    f1_median: float
    f2_median: float
    f3_median: float | None
    f1_std: float
    f2_std: float


class PerVowelFormantPayload(TypedDict, total=False):
    """Serialized per-vowel formant payload."""

    aggregate: FormantAggregatePayload
    vowel_segments: list[VowelSegmentPayload]
    vowel_summaries: list[VowelClassSummaryPayload]


class FormantPayload(TypedDict, total=False):
    """Serialized formant payload embedded in a benchmark result row."""

    available_modes: list[str]
    f1_median: float
    f2_median: float
    f3_median: float | None
    f4_median: float
    formant_ceiling_hz: float
    formant_dispersion_hz: float
    vtl_cm: float
    num_voiced_frames: int
    whole_recording: WholeRecordingFormantPayload
    per_vowel: PerVowelFormantPayload


class HarmonicityPayload(TypedDict):
    """Serialized harmonicity payload embedded in a benchmark result row."""

    mean_hnr_db: float


class IntensityPayload(TypedDict, total=False):
    """Serialized intensity payload embedded in a benchmark result row."""

    mean_db: float


class VoiceQualityPayload(TypedDict, total=False):
    """Serialized voice-quality payload embedded in a benchmark result row."""

    raw_h1_h2_db: float
    corrected_h1_h2_db: float
    h1_a3_db: float
    preferred_metric: PreferredMetricName
    raw_h1_h2_suppressed_at_high_f0: bool
    cpps_db: float
    jitter_local_percent: float
    shimmer_local_percent: float
    alpha_ratio_db: float
    hammarberg_index_db: float
    spectral_slope_db_per_oct: float
    correction_failed: bool


class AnalysisPayload(TypedDict):
    """Serialized analysis result payload stored in benchmark rows."""

    analysis_method_version: NotRequired[str | dict[str, str]]
    audio_info: AudioInfoPayload
    pitch: PitchPayload
    formants: FormantPayload
    harmonicity: HarmonicityPayload
    intensity: NotRequired[IntensityPayload]
    voice_quality: NotRequired[VoiceQualityPayload]
    pitch_reference: NotRequired[PitchReferencePayload]
    spectral_tilt: NotRequired[float]
    timestamp: str
