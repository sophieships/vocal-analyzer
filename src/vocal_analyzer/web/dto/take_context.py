"""Take context at the API boundary."""

from typing import Any, Literal

from pydantic import ConfigDict, Field, model_validator

from vocal_analyzer.exercises.take_context import (
    TakeContext,
    TakeExercise,
    TakeFeedback,
    TakeScoreMethod,
    TakeSupplied,
    TakeTarget,
)
from vocal_analyzer.web.dto._base import BaseDTO


class TakeContextView(BaseDTO):
    model_config = ConfigDict(allow_inf_nan=False)
    context_version: Literal["take-context-v1"] = "take-context-v1"
    record_id: str
    started_at: str = Field(
        pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T"
        r"([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]+)?"
        r"(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$"
    )
    exercise: TakeExercise | None
    score_method: TakeScoreMethod | None
    target: TakeTarget
    supplied: TakeSupplied
    feedback: TakeFeedback
    sequence_outcome: Literal["complete", "incomplete"] | None = None
    snapshot_source_record_id: str | None = None
    assessment_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _validate_context(cls, data: Any) -> Any:
        TakeContext.validate_dict(data)
        return data

    @classmethod
    def from_domain(cls, context: TakeContext) -> "TakeContextView":
        return cls.model_validate(context.to_dict())
