"""Shared data models for the local regression harness."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import Literal, NotRequired, TypeAlias, TypedDict

from vocal_analyzer.models.results import PreferredMetricName, VowelClassName

ArchiveFormat = Literal[
    "tar.bz2",
    "tar.gz",
    "zip",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "synthetic_formants",
    "klattwerk_anchors",
]
ControlFormat = Literal["wav", "mp3"]
BenchmarkSourceKind = Literal["public", "private", "derived"]
Redistribution = Literal["free", "attribution", "non_commercial", "by_request"]
ComparisonMismatchReason = Literal[
    "missing_in_second_run",
    "payload_mismatch",
    "missing_in_first_run",
]

VALID_ARCHIVE_FORMATS: tuple[ArchiveFormat, ...] = (
    "tar.bz2",
    "tar.gz",
    "zip",
    "hf_rows",
    "mendeley_public_dataset",
    "ptdb_tug_http",
    "synthetic_formants",
    "klattwerk_anchors",
)
VALID_CONTROL_FORMATS: tuple[ControlFormat, ...] = ("wav", "mp3")


class GitMetadata(TypedDict):
    """Git metadata embedded in benchmark artifacts."""

    sha: str
    short_sha: str
    branch: str
    dirty: bool


class EnvironmentMetadata(TypedDict):
    """Local environment metadata embedded in benchmark artifacts."""

    machine: str
    platform: str
    python_version: str
    parselmouth_version: str


class RunSummary(TypedDict):
    """Compact run summary written to markdown and history."""

    total_files: int
    passed_files: int
    failed_files: int
    buckets: dict[str, int]
    source_kinds: dict[str, int]


class RunMetadata(TypedDict):
    """Top-level benchmark run metadata JSON payload."""

    timestamp: str
    suite: str
    subset: str
    # "off" (the pinned default) or "on" (the corridor ceiling search).
    # NotRequired because run directories and baseline bundles produced by
    # checkouts predating this field genuinely lack it; readers default to "off".
    corridor: NotRequired[str]
    baseline_version: str
    git: GitMetadata
    environment: EnvironmentMetadata
    artifact_dir: str
    # Set only by diagnostic runs that change an analysis setting in-process
    # (benchmarks.f1_bias_survey --pre-emphasis-trial); such a run cannot be blessed.
    analysis_override: NotRequired[dict[str, float]]


class ComparisonPlaceholder(TypedDict):
    """Initial comparison.json payload before baseline comparison runs."""

    status: str
    summary: str


class CorpusEntryMetadata(TypedDict):
    """Metadata copied from one corpus manifest entry into a result row."""

    entry_id: str
    dataset: str
    archive_key: str
    source_name: str
    speaker_id: str
    language: str
    bucket: str
    expected_stressor: str
    tags: list[str]
    relation_group: str | None
    relation_role: str | None
    license_note: str | None
    stage: NotRequired[str | None]
    speaker_profile_id: NotRequired[str | None]
    recording_conditions: NotRequired[dict[str, object] | None]
    expected_values: NotRequired[dict[str, object] | None]
    reference_source: NotRequired[dict[str, object] | None]
    comparator_metadata: NotRequired[dict[str, object] | None]
    expected_warnings: NotRequired[frozenset[str]]


class DerivedControlMetadata(TypedDict):
    """Metadata copied from one derived control definition into a result row."""

    control_id: str
    base_entry_id: str
    output_name: str
    format: ControlFormat
    description: str
    stressor_family: NotRequired[str]
    stressor_sweep: NotRequired[str]
    stressor_severity: NotRequired[str]
    stressor_parameters: NotRequired[dict[str, object]]
    expected_warnings: NotRequired[frozenset[str]]


BenchmarkEntryMetadata: TypeAlias = CorpusEntryMetadata | DerivedControlMetadata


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
    """Serialized PTDB-TUG REF-vs-analyzer pitch metrics."""

    method: str
    time_step_s: float
    gross_pitch_error_threshold: float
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
    residual_h1_db: float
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


class BenchmarkResultRow(TypedDict):
    """Structured result payload written when one benchmark entry succeeds."""

    entry_id: str
    dataset: str
    bucket: str
    speaker_id: str
    source_kind: BenchmarkSourceKind
    analysis_path: str
    analysis_modes: list[str]
    metadata: BenchmarkEntryMetadata
    result: AnalysisPayload
    classifications: dict[str, str]
    summary: str
    insight_count: int


class BenchmarkFailureRow(TypedDict):
    """Structured failure payload written when one benchmark entry cannot run."""

    entry_id: str
    dataset: str
    bucket: str
    speaker_id: str
    source_kind: BenchmarkSourceKind
    analysis_path: str
    error_type: str
    error: str
    traceback: str


class ExactRowMismatch(TypedDict):
    """One exact-stability mismatch after normalization."""

    entry_id: str
    reason: ComparisonMismatchReason


class StabilityResult(TypedDict):
    """Top-level exact-stability result payload."""

    first_run: str
    second_run: str
    mismatches: list[ExactRowMismatch]
    passed: bool
    suite: str
    subset: str
    corridor: str


class MetricDeltaFinding(TypedDict):
    """A metric exceeded its allowed tolerance."""

    entry_id: str
    kind: Literal["metric_delta"]
    metric: str
    expected: float
    actual: float
    delta: float
    allowed: float


class ClassificationFlipFinding(TypedDict):
    """A classified metric changed category versus baseline."""

    entry_id: str
    kind: Literal["classification_flip"]
    metric: str
    expected: str
    actual: str


class RunFailureFinding(TypedDict):
    """An entry that was in the baseline failed during the current run."""

    entry_id: str
    kind: Literal["run_failure"]
    error_type: str
    error: str


class RelationFinding(TypedDict):
    """A directional relation check failed or warned."""

    severity: Literal["fail", "warn"]
    kind: Literal["relation"]
    group: str
    message: str


class RelationSkippedFinding(TypedDict):
    """A relation check was skipped due to incompatible data."""

    severity: Literal["fail", "warn"]
    kind: Literal["relation_skipped"]
    group: str
    message: str


class MissingBaselineFinding(TypedDict):
    """An entry in the current run has no corresponding baseline row."""

    entry_id: str
    kind: Literal["missing_baseline"]


class MissingInRunFinding(TypedDict):
    """A baseline entry is absent from both results and failures."""

    entry_id: str
    kind: Literal["missing_in_current_run"]


class MissingMetricFinding(TypedDict):
    """A metric present in baseline is absent from the current run."""

    entry_id: str
    kind: Literal["missing_metric"]
    metric: str


class NewClassificationFinding(TypedDict):
    """A classification metric appeared that was absent in baseline."""

    entry_id: str
    kind: Literal["new_classification"]
    metric: str
    actual: str


class GoldStandardDeviationFinding(TypedDict):
    """A measured value diverged from a row-level external reference."""

    entry_id: str
    kind: Literal["gold_standard_deviation"]
    metric: str
    expected: float
    actual: float
    delta: float
    allowed: float


class ComparatorDeltaFinding(TypedDict):
    """An independent comparator's reading diverged from ours beyond tolerance."""

    entry_id: str
    kind: Literal["comparator_delta"]
    metric: str
    comparator: str
    expected: float
    actual: float
    delta: float
    allowed: float


class ComparatorSkippedFinding(TypedDict):
    """An independent comparator result was present but could not be compared."""

    entry_id: str
    kind: Literal["comparator_skipped"]
    reason: str
    comparator: NotRequired[str]
    status: NotRequired[str]


class ExpectedWarningMissingFinding(TypedDict):
    """An entry declared an expected warning the analyzer never fired."""

    entry_id: str
    kind: Literal["expected_warning_missing"]
    reason_code: str


class UnexpectedWarningFiredFinding(TypedDict):
    """The analyzer fired a warning not declared in expected_warnings."""

    entry_id: str
    kind: Literal["unexpected_warning_fired"]
    reason_code: str


ComparisonFinding: TypeAlias = (
    MetricDeltaFinding
    | ClassificationFlipFinding
    | RunFailureFinding
    | RelationFinding
    | RelationSkippedFinding
    | MissingBaselineFinding
    | MissingInRunFinding
    | MissingMetricFinding
    | NewClassificationFinding
    | GoldStandardDeviationFinding
    | ComparatorDeltaFinding
    | ComparatorSkippedFinding
    | ExpectedWarningMissingFinding
    | UnexpectedWarningFiredFinding
)


def metric_delta_finding(
    *,
    entry_id: str,
    metric: str,
    expected: float,
    actual: float,
    delta: float,
    allowed: float,
) -> MetricDeltaFinding:
    return {
        "entry_id": entry_id,
        "kind": "metric_delta",
        "metric": metric,
        "expected": expected,
        "actual": actual,
        "delta": delta,
        "allowed": allowed,
    }


def classification_flip_finding(
    *,
    entry_id: str,
    metric: str,
    expected: str,
    actual: str,
) -> ClassificationFlipFinding:
    return {
        "entry_id": entry_id,
        "kind": "classification_flip",
        "metric": metric,
        "expected": expected,
        "actual": actual,
    }


def run_failure_finding(
    *,
    entry_id: str,
    error_type: str,
    error: str,
) -> RunFailureFinding:
    return {
        "entry_id": entry_id,
        "kind": "run_failure",
        "error_type": error_type,
        "error": error,
    }


def relation_finding(
    *,
    severity: Literal["fail", "warn"],
    group: str,
    message: str,
) -> RelationFinding:
    return {
        "severity": severity,
        "kind": "relation",
        "group": group,
        "message": message,
    }


def relation_skipped_finding(
    *,
    severity: Literal["fail", "warn"],
    group: str,
    message: str,
) -> RelationSkippedFinding:
    return {
        "severity": severity,
        "kind": "relation_skipped",
        "group": group,
        "message": message,
    }


def missing_baseline_finding(*, entry_id: str) -> MissingBaselineFinding:
    return {"entry_id": entry_id, "kind": "missing_baseline"}


def missing_in_run_finding(*, entry_id: str) -> MissingInRunFinding:
    return {"entry_id": entry_id, "kind": "missing_in_current_run"}


def missing_metric_finding(*, entry_id: str, metric: str) -> MissingMetricFinding:
    return {"entry_id": entry_id, "kind": "missing_metric", "metric": metric}


def new_classification_finding(
    *,
    entry_id: str,
    metric: str,
    actual: str,
) -> NewClassificationFinding:
    return {
        "entry_id": entry_id,
        "kind": "new_classification",
        "metric": metric,
        "actual": actual,
    }


def gold_standard_deviation_finding(
    *,
    entry_id: str,
    metric: str,
    expected: float,
    actual: float,
    delta: float,
    allowed: float,
) -> GoldStandardDeviationFinding:
    return {
        "entry_id": entry_id,
        "kind": "gold_standard_deviation",
        "metric": metric,
        "expected": expected,
        "actual": actual,
        "delta": delta,
        "allowed": allowed,
    }


def comparator_delta_finding(
    *,
    entry_id: str,
    metric: str,
    comparator: str,
    expected: float,
    actual: float,
    delta: float,
    allowed: float,
) -> ComparatorDeltaFinding:
    return {
        "entry_id": entry_id,
        "kind": "comparator_delta",
        "metric": metric,
        "comparator": comparator,
        "expected": expected,
        "actual": actual,
        "delta": delta,
        "allowed": allowed,
    }


def comparator_skipped_finding(
    *,
    entry_id: str,
    reason: str,
    comparator: str | None = None,
    status: str | None = None,
) -> ComparatorSkippedFinding:
    finding: ComparatorSkippedFinding = {
        "entry_id": entry_id,
        "kind": "comparator_skipped",
        "reason": reason,
    }
    if comparator is not None:
        finding["comparator"] = comparator
    if status is not None:
        finding["status"] = status
    return finding


def expected_warning_missing_finding(
    *,
    entry_id: str,
    reason_code: str,
) -> ExpectedWarningMissingFinding:
    return {
        "entry_id": entry_id,
        "kind": "expected_warning_missing",
        "reason_code": reason_code,
    }


def unexpected_warning_fired_finding(
    *,
    entry_id: str,
    reason_code: str,
) -> UnexpectedWarningFiredFinding:
    return {
        "entry_id": entry_id,
        "kind": "unexpected_warning_fired",
        "reason_code": reason_code,
    }


class ComparisonSummary(TypedDict):
    """Summary counts for a baseline comparison."""

    failure_count: int
    warning_count: int
    info_count: NotRequired[int]


class ComparisonResult(TypedDict):
    """Top-level against-baseline comparison payload."""

    baseline_name: str
    run_dir: str
    total_files: int
    failures: list[ComparisonFinding]
    warnings: list[ComparisonFinding]
    info: NotRequired[list[ComparisonFinding]]
    passed: bool
    summary: ComparisonSummary


class ControlReportRow(TypedDict):
    """Report row returned after generating one derived control."""

    control_id: str
    base_entry_id: str
    output_name: str
    format: ControlFormat
    description: str
    path: str


class HistoryRecord(TypedDict):
    """Append-only benchmark history row."""

    mode: str
    timestamp: str
    suite: str
    baseline_version: str
    branch: str
    short_sha: str
    dirty: bool
    machine: str
    python_version: str
    parselmouth_version: str
    pass_count: int
    warn_count: int
    fail_count: int
    artifact_dir: str


@dataclass(frozen=True)
class ArchiveSpec:
    """A downloadable archive that contains one or more corpus files."""

    key: str
    url: str
    format: ArchiveFormat
    expected_digest: str | None = None
    digest_algorithm: str = "sha256"
    note: str | None = None
    license_spdx: str | None = None
    commercial_use: bool | None = None
    redistribution: Redistribution | None = None

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("ArchiveSpec.key must be non-empty")
        if not self.url:
            raise ValueError(f"ArchiveSpec '{self.key}' must define a URL")
        if self.format not in VALID_ARCHIVE_FORMATS:
            raise ValueError(f"ArchiveSpec '{self.key}' uses unsupported format '{self.format}'")
        if not self.digest_algorithm:
            raise ValueError(f"ArchiveSpec '{self.key}' must define a digest algorithm")
        if self.expected_digest == "":
            raise ValueError(f"ArchiveSpec '{self.key}' cannot use an empty expected_digest")
        if self.redistribution is not None and self.redistribution not in {
            "free",
            "attribution",
            "non_commercial",
            "by_request",
        }:
            raise ValueError(
                f"ArchiveSpec '{self.key}' uses unsupported redistribution '{self.redistribution}'"
            )


@dataclass(frozen=True)
class CorpusEntry:
    """One benchmark file plus the metadata used for reporting and grouping."""

    entry_id: str
    dataset: str
    archive_key: str
    source_name: str
    speaker_id: str
    language: str
    bucket: str
    expected_stressor: str
    tags: tuple[str, ...] = field(default_factory=tuple)
    relation_group: str | None = None
    relation_role: str | None = None
    license_note: str | None = None
    stage: Literal["pre", "mid", "post"] | None = None
    speaker_profile_id: str | None = None
    recording_conditions: dict[str, object] | None = None
    expected_values: dict[str, object] | None = None
    reference_source: dict[str, object] | None = None
    comparator_metadata: dict[str, object] | None = None
    expected_warnings: frozenset[str] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        for field_name in (
            "entry_id",
            "dataset",
            "archive_key",
            "source_name",
            "speaker_id",
            "language",
            "bucket",
            "expected_stressor",
        ):
            if not getattr(self, field_name):
                raise ValueError(f"CorpusEntry.{field_name} must be non-empty")
        object.__setattr__(self, "tags", tuple(self.tags))
        if any(not isinstance(tag, str) or not tag for tag in self.tags):
            raise ValueError(f"CorpusEntry '{self.entry_id}' tags must be non-empty strings")
        if (self.relation_group is None) != (self.relation_role is None):
            raise ValueError(
                f"CorpusEntry '{self.entry_id}' must define relation_group "
                "and relation_role together"
            )
        if self.stage is not None and self.stage not in {"pre", "mid", "post"}:
            raise ValueError(f"CorpusEntry '{self.entry_id}' uses unsupported stage '{self.stage}'")
        for field_name in (
            "recording_conditions",
            "expected_values",
            "reference_source",
            "comparator_metadata",
        ):
            value = getattr(self, field_name)
            if value is not None and not isinstance(value, dict):
                raise ValueError(
                    f"CorpusEntry '{self.entry_id}' field {field_name} must be an object"
                )
        object.__setattr__(self, "expected_warnings", frozenset(self.expected_warnings))
        if any(not isinstance(warning, str) or not warning for warning in self.expected_warnings):
            raise ValueError(
                f"CorpusEntry '{self.entry_id}' expected_warnings must be non-empty strings"
            )

    @property
    def normalized_name(self) -> str:
        return f"{self.entry_id}.wav"


@dataclass(frozen=True)
class SuiteManifest:
    """A named corpus suite plus its source archives."""

    name: str
    version: str
    archives: Mapping[str, ArchiveSpec]
    entries: tuple[CorpusEntry, ...]
    metric_tolerances: Mapping[str, object] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("SuiteManifest.name must be non-empty")
        if not self.version:
            raise ValueError(f"SuiteManifest '{self.name}' must define a version")

        archives = dict(self.archives)
        for key, spec in archives.items():
            if spec.key != key:
                raise ValueError(
                    f"SuiteManifest '{self.name}' archive key '{key}' "
                    f"does not match spec.key '{spec.key}'"
                )
        object.__setattr__(self, "archives", MappingProxyType(archives))
        object.__setattr__(self, "entries", tuple(self.entries))
        object.__setattr__(
            self,
            "metric_tolerances",
            MappingProxyType(dict(self.metric_tolerances)),
        )

        archive_keys = set(archives)
        seen_entry_ids: set[str] = set()
        for entry in self.entries:
            if entry.entry_id in seen_entry_ids:
                raise ValueError(
                    f"SuiteManifest '{self.name}' contains duplicate entry_id '{entry.entry_id}'"
                )
            seen_entry_ids.add(entry.entry_id)
            if entry.archive_key not in archive_keys:
                raise ValueError(
                    f"CorpusEntry '{entry.entry_id}' references unknown "
                    f"archive '{entry.archive_key}'"
                )

    def archive(self, key: str) -> ArchiveSpec:
        return self.archives[key]

    def __reduce__(self) -> tuple:
        return type(self), (
            self.name,
            self.version,
            dict(self.archives),
            self.entries,
            dict(self.metric_tolerances),
        )

    def by_bucket(self, bucket: str) -> tuple[CorpusEntry, ...]:
        return tuple(entry for entry in self.entries if entry.bucket == bucket)

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "version": self.version,
            "archives": {key: asdict(value) for key, value in self.archives.items()},
            "entries": [asdict(entry) for entry in self.entries],
            "metric_tolerances": dict(self.metric_tolerances),
        }
