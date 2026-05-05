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
# field are read as if they carried the same value.
SCHEMA_VERSION = "1"
_LEGACY_VERSION_LOGGED: set[str] = set()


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
        if "schema_version" not in data:
            session_id = data.get("id", "<unknown>")
            if session_id not in _LEGACY_VERSION_LOGGED:
                logger.info(
                    "Migrating in-memory: history.json row for session %s "
                    "lacks schema_version; treating as %s.",
                    session_id,
                    SCHEMA_VERSION,
                )
                _LEGACY_VERSION_LOGGED.add(session_id)
        return cls(
            id=data["id"],
            timestamp=data["timestamp"],
            file_path=data["file_path"],
            label=data.get("label"),
            result=AnalysisResult.from_dict(data["result"]),
        )
