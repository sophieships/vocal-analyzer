"""DTOs for the private-embedding speaker-similarity trajectory."""

from __future__ import annotations

from typing import Literal

from vocal_analyzer.web.dto._base import BaseDTO


class SimilarityTrajectoryReferenceView(BaseDTO):
    kind: Literal["earliest_session", "speaker_reference"]
    id: str
    label: str
    created_at: str
    embedding_model_name: str
    embedding_model_version: str


class SimilarityTrajectoryPointView(BaseDTO):
    session_id: str
    label: str
    timestamp: str
    similarity: float


class SimilarityTrajectoryView(BaseDTO):
    reference: SimilarityTrajectoryReferenceView | None
    points: tuple[SimilarityTrajectoryPointView, ...]
    unavailable_session_count: int
