"""Shared data models for the local regression harness."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ArchiveSpec:
    """A downloadable archive that contains one or more corpus files."""

    key: str
    url: str
    format: str
    expected_digest: str | None = None
    digest_algorithm: str = "sha256"
    note: str | None = None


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

    @property
    def normalized_name(self) -> str:
        return f"{self.entry_id}.wav"


@dataclass(frozen=True)
class SuiteManifest:
    """A named corpus suite plus its source archives."""

    name: str
    version: str
    archives: dict[str, ArchiveSpec]
    entries: tuple[CorpusEntry, ...]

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


@dataclass(frozen=True)
class MaterializedEntry:
    """Resolved local paths for a downloaded benchmark entry."""

    entry: CorpusEntry
    raw_path: Path
    normalized_path: Path
