"""Session model for persisting analysis results."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from vocal_analyzer.models.results import AnalysisResult

# Bumped when the on-disk shape of history.json rows changes in a way that
# requires migration. Reads hard-fail on any other version; run
# `vocal-analyzer migrate` to upgrade local developer data.
SCHEMA_VERSION = "2"


class UnsupportedSchemaVersionError(Exception):
    """A history.json row carries a schema_version this code does not understand."""

    def __init__(self, found: str, expected: str) -> None:
        super().__init__(
            f"Unsupported schema_version {found!r}; this build understands "
            f"{expected!r}. Run `vocal-analyzer migrate` to upgrade stored sessions.",
        )
        self.found = found
        self.expected = expected


@dataclass
class Session:
    """A timestamped analysis session, ready for storage."""

    id: str
    timestamp: str
    file_path: str
    label: str | None
    result: AnalysisResult

    @classmethod
    def from_result(
        cls,
        result: AnalysisResult,
        label: str | None = None,
    ) -> Session:
        return cls(
            id=str(uuid.uuid4()),
            timestamp=datetime.now(UTC).isoformat(),
            file_path=result.audio_info.file_path,
            label=label,
            result=result,
        )

    def to_dict(self) -> dict:
        return {
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "timestamp": self.timestamp,
            "file_path": self.file_path,
            "label": self.label,
            "result": self.result.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Session:
        found = data.get("schema_version")
        if found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=str(found), expected=SCHEMA_VERSION,
            )
        return cls(
            id=data["id"],
            timestamp=data["timestamp"],
            file_path=data["file_path"],
            label=data.get("label"),
            result=AnalysisResult.from_dict(data["result"]),
        )
