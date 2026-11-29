"""Corpus and control models for the local benchmark harness."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import Literal, NotRequired, TypedDict

from benchmarks.archive_formats import ARCHIVE_FORMATS, ArchiveFormat
from vocal_analyzer.benchmark_reader import models as artifact_models

Redistribution = Literal["free", "attribution", "non_commercial", "by_request"]
Lane = Literal["public-open", "public-extended", "gold-standard", "private-local"]
VALID_CONTROL_FORMATS: tuple[artifact_models.ControlFormat, ...] = ("wav", "mp3")


ComparisonMismatchReason = Literal[
    "missing_in_second_run",
    "payload_mismatch",
    "missing_in_first_run",
]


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


class ControlReportRow(TypedDict):
    """Report row returned after generating one derived control."""

    control_id: str
    base_entry_id: str
    output_name: str
    format: artifact_models.ControlFormat
    description: str
    path: str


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
        if self.format not in ARCHIVE_FORMATS:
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


def suite_lane(suite_name: str, manifest: SuiteManifest) -> Lane:
    """Classify a suite by the most restrictive archive license its manifest uses."""
    if suite_name in {"private-local", "palette"}:
        return "private-local"
    if suite_name in {"gold-standard", "pvqd-pilot", "klattwerk-anchors"}:
        return "gold-standard"
    for spec in manifest.archives.values():
        if (
            spec.license_spdx is None
            or spec.commercial_use is not True
            or spec.redistribution not in {"free", "attribution"}
            or spec.license_spdx == "CC-BY-NC-SA-4.0"
        ):
            return "public-extended"
    return "public-open"
