"""Session model for persisting analysis results."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from vocal_analyzer.models.results import AnalysisResult

logger = logging.getLogger(__name__)

# Bumped when the on-disk shape of history.json rows changes in a way that
# requires migration. New writes carry this value; legacy rows without the
# field are read as if they carried it. A row with a *different* explicit
# value is rejected via UnsupportedSchemaVersionError.
SCHEMA_VERSION = "1"
_legacy_version_logged = False  # log once per process


class UnsupportedSchemaVersionError(Exception):
    """A history.json row carries a schema_version this code does not understand."""

    def __init__(self, found: str, expected: str) -> None:
        super().__init__(
            f"Unsupported schema_version {found!r}; this build understands {expected!r}",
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
        if found is None:
            global _legacy_version_logged
            if not _legacy_version_logged:
                logger.info(
                    "Encountered legacy history.json row without "
                    "schema_version (first such read this process); "
                    "treating as %s.",
                    SCHEMA_VERSION,
                )
                _legacy_version_logged = True
        elif found != SCHEMA_VERSION:
            raise UnsupportedSchemaVersionError(
                found=found, expected=SCHEMA_VERSION,
            )
        return cls(
            id=data["id"],
            timestamp=data["timestamp"],
            file_path=data["file_path"],
            label=data.get("label"),
            result=AnalysisResult.from_dict(data["result"]),
        )
