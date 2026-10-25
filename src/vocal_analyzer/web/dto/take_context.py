"""Take context at the API boundary."""

from typing import Annotated, Any, Literal

from pydantic import ConfigDict, StringConstraints, model_validator

from vocal_analyzer.exercises.take_context import (
    UUID_PATTERN,
    StartedAt,
    StoredRecordId,
    TakeContext,
    TakeExercise,
    TakeFeedback,
    TakeScoreMethod,
    TakeSupplied,
    TakeTarget,
)
from vocal_analyzer.web.dto._base import BaseDTO

# The id a client makes for a new practice record, analysis or take: a lowercase UUID.
RecordId = Annotated[str, StringConstraints(pattern=f"^{UUID_PATTERN}$")]


class TakeContextView(BaseDTO):
    model_config = ConfigDict(allow_inf_nan=False)
    context_version: Literal["take-context-v1"] = "take-context-v1"
    record_id: StoredRecordId
    started_at: StartedAt
    exercise: TakeExercise | None
    score_method: TakeScoreMethod | None
    target: TakeTarget
    supplied: TakeSupplied
    feedback: TakeFeedback
    sequence_outcome: Literal["complete", "incomplete"] | None = None
    snapshot_source_record_id: StoredRecordId | None = None
    assessment_id: StoredRecordId | None = None

    @model_validator(mode="before")
    @classmethod
    def _validate_context(cls, data: Any) -> Any:
        TakeContext.validate_dict(data)
        return data

    @classmethod
    def from_domain(cls, context: TakeContext) -> "TakeContextView":
        return cls.model_validate(context.to_dict())
