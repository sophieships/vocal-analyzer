"""Request and response models for synthesis sketches."""

from __future__ import annotations

from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from vocal_analyzer.synthesis import SketchParams
from vocal_analyzer.web.dto._base import BaseDTO


class SketchRequest(BaseDTO):
    model_config = ConfigDict(
        json_schema_extra={
            "anyOf": [
                {
                    "properties": {
                        "kind": {"const": "take"},
                        "session_id": {"type": "string"},
                        "vowel": {"type": "null"},
                    },
                    "required": ["session_id"],
                },
                {"properties": {"kind": {"const": "target"}, "session_id": {"type": "null"}}},
            ]
        }
    )

    kind: Literal["take", "target"]
    session_id: str | None = None
    vowel: Literal["a", "i", "u"] | None = None
    duration_s: float = Field(1.5, ge=0.5, le=4.0)

    @model_validator(mode="after")
    def _check_kind(self) -> SketchRequest:
        if self.kind == "take":
            if self.session_id is None:
                raise ValueError("take requires session_id")
            if self.vowel is not None:
                raise ValueError("take rejects vowel")
        elif self.session_id is not None:
            raise ValueError("target rejects session_id")
        return self


class SketchParamsView(BaseDTO):
    f0_hz: float
    formants_hz: list[float]
    bandwidths_hz: list[float]
    oq: float
    tilt_db: float
    ah_db: float
    duration_s: float
    provenance: list[str]
    vowel: str | None
    measured_slope_db_per_oct: float | None

    @classmethod
    def from_params(cls, params: SketchParams) -> SketchParamsView:
        return cls(
            f0_hz=params.f0_hz,
            formants_hz=list(params.formants_hz),
            bandwidths_hz=list(params.bandwidths_hz),
            oq=params.oq,
            tilt_db=params.tilt_db,
            ah_db=params.ah_db,
            duration_s=params.duration_s,
            provenance=list(params.provenance),
            vowel=params.vowel,
            measured_slope_db_per_oct=params.measured_slope_db_per_oct,
        )


class SketchView(BaseDTO):
    params: SketchParamsView
    wav_base64: str
