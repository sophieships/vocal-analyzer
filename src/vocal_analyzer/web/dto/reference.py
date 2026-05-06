"""DTOs for speaker-reference endpoints."""

from __future__ import annotations

from vocal_analyzer.storage.enrollments import Enrollment
from vocal_analyzer.web.dto._base import BaseDTO


class ReferenceView(BaseDTO):
    name: str
    embedding_model_name: str
    embedding_model_version: str
    created_at: str

    @classmethod
    def from_enrollment(cls, enrollment: Enrollment) -> ReferenceView:
        return cls(
            name=enrollment.name,
            embedding_model_name=enrollment.embedding_model_name,
            embedding_model_version=enrollment.embedding_model_version,
            created_at=enrollment.created_at,
        )


class ReferenceList(BaseDTO):
    references: tuple[ReferenceView, ...]
