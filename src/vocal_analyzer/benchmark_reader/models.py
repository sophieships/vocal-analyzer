"""Models for benchmark run and comparison artifacts."""

from __future__ import annotations

from typing import Literal, NotRequired, TypeAlias, TypedDict

from vocal_analyzer.benchmark_reader.result_payloads import AnalysisPayload, CorpusEntryMetadata

ControlFormat = Literal["wav", "mp3"]
BenchmarkSourceKind = Literal["public", "private", "derived"]


class DerivedControlMetadata(TypedDict):
    """Metadata copied from one derived control definition into a result row."""

    control_id: str  # noqa: V107
    base_entry_id: str  # noqa: V107
    output_name: str  # noqa: V107
    format: ControlFormat
    description: str
    stressor_family: NotRequired[str]  # noqa: V107
    stressor_sweep: NotRequired[str]  # noqa: V107
    stressor_severity: NotRequired[str]  # noqa: V107
    stressor_parameters: NotRequired[dict[str, object]]  # noqa: V107
    expected_warnings: NotRequired[frozenset[str]]  # noqa: V107


BenchmarkEntryMetadata: TypeAlias = CorpusEntryMetadata | DerivedControlMetadata


class BenchmarkResultRow(TypedDict):
    """Structured result payload written when one benchmark entry succeeds."""

    entry_id: str
    dataset: str  # noqa: V107
    bucket: str
    speaker_id: str  # noqa: V107
    source_kind: BenchmarkSourceKind  # noqa: V107
    analysis_path: str  # noqa: V107
    analysis_modes: list[str]  # noqa: V107
    metadata: BenchmarkEntryMetadata
    result: AnalysisPayload
    classifications: dict[str, str]  # noqa: V107
    summary: str
    insight_count: int  # noqa: V107


class BenchmarkFailureRow(TypedDict):
    """Structured failure payload written when one benchmark entry cannot run."""

    entry_id: str
    dataset: str  # noqa: V107
    bucket: str
    speaker_id: str  # noqa: V107
    source_kind: BenchmarkSourceKind  # noqa: V107
    analysis_path: str  # noqa: V107
    error_type: str
    error: str
    traceback: str  # noqa: V107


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
    warning_count: int  # noqa: V107
    info_count: NotRequired[int]  # noqa: V107


class ComparisonResult(TypedDict):
    """Top-level against-baseline comparison payload."""

    baseline_name: str
    run_dir: str
    total_files: int  # noqa: V107
    failures: list[ComparisonFinding]
    warnings: list[ComparisonFinding]
    info: NotRequired[list[ComparisonFinding]]
    passed: bool  # noqa: V107
    summary: ComparisonSummary
