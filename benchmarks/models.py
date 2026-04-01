"""Shared data models for the local regression harness."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from types import MappingProxyType
from typing import Literal, TypedDict

ArchiveFormat = Literal["tar.bz2", "tar.gz", "zip", "hf_rows"]


class BenchmarkFailureRow(TypedDict):
    """Structured failure payload written when one benchmark entry cannot run."""

    entry_id: str
    dataset: str
    bucket: str
    speaker_id: str
    source_kind: str
    analysis_path: str
    error_type: str
    error: str
    traceback: str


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

    def __post_init__(self) -> None:
        if not self.key:
            raise ValueError("ArchiveSpec.key must be non-empty")
        if not self.url:
            raise ValueError(f"ArchiveSpec '{self.key}' must define a URL")
        if not self.digest_algorithm:
            raise ValueError(f"ArchiveSpec '{self.key}' must define a digest algorithm")
        if self.expected_digest == "":
            raise ValueError(f"ArchiveSpec '{self.key}' cannot use an empty expected_digest")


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
        if (self.relation_group is None) != (self.relation_role is None):
            raise ValueError(
                f"CorpusEntry '{self.entry_id}' must define relation_group "
                "and relation_role together"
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

    def by_bucket(self, bucket: str) -> tuple[CorpusEntry, ...]:
        return tuple(entry for entry in self.entries if entry.bucket == bucket)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "version": self.version,
            "archives": {key: asdict(value) for key, value in self.archives.items()},
            "entries": [asdict(entry) for entry in self.entries],
        }
