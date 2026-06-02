"""TVQ-MtF / TWVQ numeric scoring.

The questionnaire item wording is copyrighted by the instrument authors, so the
runtime contract stores numbered item responses and score metadata rather than
reprinting the prompt text.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from typing import Any, Final

TVQ_MTF_SCHEMA_VERSION: Final[str] = "tvq-mtf-response-v1"
TVQ_MTF_INSTRUMENT_VERSION: Final[str] = "tvq-mtf-2012"
TVQ_MTF_ITEM_COUNT: Final[int] = 30
TVQ_MTF_MIN_ITEM_SCORE: Final[int] = 1
TVQ_MTF_MAX_ITEM_SCORE: Final[int] = 4
TVQ_MTF_MIN_TOTAL_SCORE: Final[int] = (
    TVQ_MTF_ITEM_COUNT * TVQ_MTF_MIN_ITEM_SCORE
)
TVQ_MTF_MAX_TOTAL_SCORE: Final[int] = (
    TVQ_MTF_ITEM_COUNT * TVQ_MTF_MAX_ITEM_SCORE
)
TVQ_MTF_RESPONSE_LABELS: Final[dict[int, str]] = {
    1: "never or rarely",
    2: "sometimes",
    3: "often",
    4: "usually or always",
}


def _string(data: Mapping[str, Any], key: str) -> str:
    value = data[key]
    if not isinstance(value, str) or not value:
        raise ValueError(f"{key} must be a non-empty string")
    return value


def _optional_string(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string or null")
    return value


def _finite(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be numeric")
    numeric = float(value)
    if not isfinite(numeric):
        raise ValueError(f"{name} must be finite")
    return numeric


def _item_score(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("TVQ-MtF responses must be integers")
    if not TVQ_MTF_MIN_ITEM_SCORE <= value <= TVQ_MTF_MAX_ITEM_SCORE:
        raise ValueError("TVQ-MtF responses must be between 1 and 4")
    return value


def _response_tuple(values: Iterable[object]) -> tuple[int, ...]:
    responses = tuple(_item_score(value) for value in values)
    if len(responses) != TVQ_MTF_ITEM_COUNT:
        raise ValueError(f"TVQ-MtF requires exactly {TVQ_MTF_ITEM_COUNT} responses")
    return responses


@dataclass(frozen=True)
class TVQMtfScore:
    """Computed TVQ-MtF score summary."""

    total: int
    mean: float
    completed_items: int = TVQ_MTF_ITEM_COUNT
    min_total: int = TVQ_MTF_MIN_TOTAL_SCORE
    max_total: int = TVQ_MTF_MAX_TOTAL_SCORE
    direction: str = "lower_scores_indicate_fewer_negative_voice_related_experiences"

    def __post_init__(self) -> None:
        if self.completed_items != TVQ_MTF_ITEM_COUNT:
            raise ValueError("completed_items must equal the instrument item count")
        if not TVQ_MTF_MIN_TOTAL_SCORE <= self.total <= TVQ_MTF_MAX_TOTAL_SCORE:
            raise ValueError("total is outside the TVQ-MtF score range")
        if self.min_total != TVQ_MTF_MIN_TOTAL_SCORE:
            raise ValueError("min_total drifted from the instrument range")
        if self.max_total != TVQ_MTF_MAX_TOTAL_SCORE:
            raise ValueError("max_total drifted from the instrument range")
        mean = _finite("mean", self.mean)
        if not TVQ_MTF_MIN_ITEM_SCORE <= mean <= TVQ_MTF_MAX_ITEM_SCORE:
            raise ValueError("mean is outside the TVQ-MtF item range")
        object.__setattr__(self, "mean", round(mean, 3))

    def to_dict(self) -> dict[str, object]:
        return {
            "total": self.total,
            "mean": self.mean,
            "completed_items": self.completed_items,
            "min_total": self.min_total,
            "max_total": self.max_total,
            "direction": self.direction,
        }


@dataclass(frozen=True)
class TVQMtfResponse:
    """One local TVQ-MtF response row."""

    id: str
    created_at: str
    responses: tuple[int, ...]
    notes: str | None = None
    linked_job_id: str | None = None
    instrument_version: str = TVQ_MTF_INSTRUMENT_VERSION
    schema_version: str = TVQ_MTF_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if self.schema_version != TVQ_MTF_SCHEMA_VERSION:
            raise ValueError(f"schema_version must be {TVQ_MTF_SCHEMA_VERSION!r}")
        if self.instrument_version != TVQ_MTF_INSTRUMENT_VERSION:
            raise ValueError(
                f"instrument_version must be {TVQ_MTF_INSTRUMENT_VERSION!r}"
            )
        if not self.id:
            raise ValueError("id must be non-empty")
        if not self.created_at:
            raise ValueError("created_at must be non-empty")
        object.__setattr__(self, "responses", _response_tuple(self.responses))

    @property
    def score(self) -> TVQMtfScore:
        total = sum(self.responses)
        return TVQMtfScore(total=total, mean=total / TVQ_MTF_ITEM_COUNT)

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "instrument_version": self.instrument_version,
            "id": self.id,
            "created_at": self.created_at,
            "responses": list(self.responses),
            "score": self.score.to_dict(),
            "notes": self.notes,
            "linked_job_id": self.linked_job_id,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> TVQMtfResponse:
        raw_responses = data.get("responses")
        if not isinstance(raw_responses, list):
            raise ValueError("responses must be an array")
        return cls(
            schema_version=_string(data, "schema_version"),
            instrument_version=_string(data, "instrument_version"),
            id=_string(data, "id"),
            created_at=_string(data, "created_at"),
            responses=_response_tuple(raw_responses),
            notes=_optional_string(data, "notes"),
            linked_job_id=_optional_string(data, "linked_job_id"),
        )


def tvq_mtf_instrument_metadata() -> dict[str, object]:
    """Return public scoring metadata without copyrighted item text."""
    return {
        "schema_version": "tvq-mtf-instrument-v1",
        "instrument": "TVQ-MtF / Trans Woman Voice Questionnaire",
        "instrument_version": TVQ_MTF_INSTRUMENT_VERSION,
        "item_count": TVQ_MTF_ITEM_COUNT,
        "item_score_min": TVQ_MTF_MIN_ITEM_SCORE,
        "item_score_max": TVQ_MTF_MAX_ITEM_SCORE,
        "total_score_min": TVQ_MTF_MIN_TOTAL_SCORE,
        "total_score_max": TVQ_MTF_MAX_TOTAL_SCORE,
        "response_labels": {
            str(key): value for key, value in TVQ_MTF_RESPONSE_LABELS.items()
        },
        "direction": "lower_scores_indicate_fewer_negative_voice_related_experiences",
        "item_text_policy": "not_bundled_copyrighted_instrument_text",
        "evidence_status": "validated_self_report",
    }
