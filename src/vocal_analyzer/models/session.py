"""Session model for persisting analysis results."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from vocal_analyzer.models.results import AnalysisResult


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
            timestamp=datetime.now(timezone.utc).isoformat(),
            file_path=result.audio_info.file_path,
            label=label,
            result=result,
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "timestamp": self.timestamp,
            "file_path": self.file_path,
            "label": self.label,
            "result": self.result.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> Session:
        return cls(
            id=data["id"],
            timestamp=data["timestamp"],
            file_path=data["file_path"],
            label=data.get("label"),
            result=AnalysisResult.from_dict(data["result"]),
        )
