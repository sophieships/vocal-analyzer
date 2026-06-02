"""Blessing gate for the first real perceived-gender model.

This module intentionally does not train a model. It records the pre-registered
software gate that must pass before any gender-perception-v1 artifact can be
blessed and surfaced by the product.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from vocal_analyzer.perception.gender import GENDER_PERCEPTION_MODEL_VERSION

GENDER_PERCEPTION_BLESSING_SCHEMA_VERSION = "gender-perception-blessing-gate-v1"


@dataclass(frozen=True)
class GenderPerceptionBlessingGate:
    """Pre-registered floors for blessing gender-perception-v1."""

    minimum_ratings: int = 500
    minimum_speakers: int = 80
    minimum_raters: int = 40
    minimum_krippendorff_alpha: float = 0.67
    maximum_macro_mae: float = 15.0

    def __post_init__(self) -> None:
        for field_name, value in {
            "minimum_ratings": self.minimum_ratings,
            "minimum_speakers": self.minimum_speakers,
            "minimum_raters": self.minimum_raters,
        }.items():
            if value < 1:
                raise ValueError(f"{field_name} must be positive")
        if not 0.0 <= self.minimum_krippendorff_alpha <= 1.0:
            raise ValueError("minimum_krippendorff_alpha must be between 0 and 1")
        if self.maximum_macro_mae < 0.0:
            raise ValueError("maximum_macro_mae must be non-negative")


@dataclass(frozen=True)
class GenderPerceptionBlessingDecision:
    """Result of evaluating one validation report against the blessing gate."""

    blessed: bool
    blocked_reasons: tuple[str, ...]
    observed: dict[str, float | int | bool | None]
    gate: GenderPerceptionBlessingGate
    model_version: str = GENDER_PERCEPTION_MODEL_VERSION
    schema_version: str = GENDER_PERCEPTION_BLESSING_SCHEMA_VERSION

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "model_version": self.model_version,
            "blessed": self.blessed,
            "blocked_reasons": list(self.blocked_reasons),
            "observed": self.observed,
            "gate": {
                "minimum_ratings": self.gate.minimum_ratings,
                "minimum_speakers": self.gate.minimum_speakers,
                "minimum_raters": self.gate.minimum_raters,
                "minimum_krippendorff_alpha": self.gate.minimum_krippendorff_alpha,
                "maximum_macro_mae": self.gate.maximum_macro_mae,
            },
        }


def evaluate_gender_perception_blessing(
    report: Mapping[str, Any],
    *,
    gate: GenderPerceptionBlessingGate | None = None,
) -> GenderPerceptionBlessingDecision:
    """Evaluate whether a real perceived-gender validation report may be blessed."""
    resolved_gate = gate or GenderPerceptionBlessingGate()
    observed = _observed_metrics(report)
    blocked: list[str] = []

    if bool(report.get("synthetic", False)):
        blocked.append("synthetic_report")
    if str(report.get("evidence_status", "")) == "synthetic_dry_run_only":
        blocked.append("synthetic_dry_run_only")
    if (observed["rating_count"] or 0) < resolved_gate.minimum_ratings:
        blocked.append("insufficient_ratings")
    if (observed["speaker_count"] or 0) < resolved_gate.minimum_speakers:
        blocked.append("insufficient_speakers")
    if (observed["rater_count"] or 0) < resolved_gate.minimum_raters:
        blocked.append("insufficient_raters")
    alpha = observed["krippendorff_alpha"]
    if alpha is None or alpha < resolved_gate.minimum_krippendorff_alpha:
        blocked.append("reliability_floor_not_met")
    macro_mae = observed["macro_mae"]
    if macro_mae is None or macro_mae > resolved_gate.maximum_macro_mae:
        blocked.append("held_out_mae_floor_not_met")

    return GenderPerceptionBlessingDecision(
        blessed=not blocked,
        blocked_reasons=tuple(blocked),
        observed=observed,
        gate=resolved_gate,
    )


def _observed_metrics(report: Mapping[str, Any]) -> dict[str, float | int | bool | None]:
    validation = _mapping(report.get("validation"))
    pooled = _mapping(validation.get("pooled"))
    score = _mapping(pooled.get("score"))
    reliability = _mapping(report.get("reliability"))
    return {
        "synthetic": bool(report.get("synthetic", False)),
        "rating_count": _optional_int(report.get("row_count")),
        "speaker_count": _optional_int(report.get("speaker_count")),
        "rater_count": _optional_int(report.get("rater_count")),
        "krippendorff_alpha": _optional_float(reliability.get("krippendorff_alpha")),
        "macro_mae": _optional_float(score.get("macro_mae")),
    }


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    if not isinstance(value, str):
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _optional_float(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Evaluate whether a perceived-gender validation report may be blessed."
    )
    parser.add_argument("report", type=Path, help="JSON validation report to evaluate")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    report = json.loads(args.report.read_text())
    decision = evaluate_gender_perception_blessing(report)
    print(json.dumps(decision.to_dict(), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
