"""The practice record: one take's lightweight summary and the bounds its details obey."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.exercises.take_context import TakeContext


@dataclass(frozen=True)
class PracticeRecord:
    """One lightweight practice-session summary."""

    id: str
    timestamp: str
    duration_seconds: float
    # None for a take practiced with no pitch band targeted (tracking-only
    # profile): there is no band to score against, so an honest record carries
    # no percentage rather than a fabricated one. Legacy records always have it.
    percent_in_target: float | None
    exercise: str | None = None
    exercise_id: str | None = None
    exercise_adherence: float | None = None
    dispersion_estimator: str | None = None
    retention_dropped_count: int = 0
    median_pitch_hz: float | None = None
    median_dispersion_hz: float | None = None
    target_low: float | None = None
    target_high: float | None = None
    # Id of the full analysis session saved from this take, if any. May
    # dangle (analysis still running, or session later deleted) — readers
    # must treat an unresolvable id as "no session".
    session_id: str | None = None
    # Guided-session metadata (all optional, all additive — legacy records
    # leave them all None; free-practice takes leave stage_kind/plan_id None
    # but do carry a feedback_mode, since fading works in free practice too):
    #   self_rating   the user's ear-first 1-5 self-rating in the recap
    #   feedback_mode which fading mode the take was practiced under (guide/…)
    #   stage_kind    the ladder stage this take belonged to (warmup/drill/…)
    #   plan_id       the guided plan the stage came from
    self_rating: int | None = None
    feedback_mode: str | None = None
    stage_kind: str | None = None
    plan_id: str | None = None
    error_unit: ErrorUnit | None = None
    median_offset: float | None = None
    offset_iqr: float | None = None
    scored_seconds: float | None = None
    segment_scores: tuple[dict[str, Any], ...] | None = None
    phrase_text: str | None = None
    chain_vowel: str | None = None
    chain_index: int | None = None
    chain_step: int | None = None
    context: TakeContext | None = None

    def __post_init__(self) -> None:
        json.dumps(self.to_dict(), allow_nan=False)
        check_practice_details(self.to_dict())
        # The target band is an ordered, all-or-nothing pair — practice-logic.ts
        # assumes low <= high. A persisted record that violates this is corrupt;
        # _coerce catches the ValueError and drops it on load.
        low, high = self.target_low, self.target_high
        if (low is None) != (high is None):
            raise ValueError("target_low and target_high must be set together")
        if low is not None and high is not None and high <= low:
            raise ValueError("target_high must be greater than target_low")
        # A self-rating, when present, is the recap's 1-5 dot scale.
        if self.self_rating is not None and not 1 <= self.self_rating <= 5:
            raise ValueError("self_rating must be between 1 and 5")

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def check_practice_details(data: dict[str, Any]) -> None:
    """Bounds shared by native writes and API validation."""
    if data.get("error_unit") not in (None, "hz", "cents"):
        raise ValueError("error_unit must be hz or cents")
    for name in ("median_offset", "offset_iqr", "scored_seconds", "goal_dwell_s", "percent_within"):
        value = data.get(name)
        if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float))):
            raise ValueError(f"{name} must be numeric")
    for name in ("offset_iqr", "scored_seconds", "goal_dwell_s"):
        if data.get(name) is not None and data[name] < 0:
            raise ValueError(f"{name} must be non-negative")
    if data.get("median_offset") is not None and data.get("error_unit") is None:
        raise ValueError("median_offset requires error_unit")
    if data.get("offset_iqr") is not None and data.get("error_unit") is None:
        raise ValueError("offset_iqr requires error_unit")
    if data.get("percent_within") is not None and not 0 <= data["percent_within"] <= 100:
        raise ValueError("percent_within must be between 0 and 100")
    if "segment_id" in data and (
        not isinstance(data["segment_id"], str) or not 1 <= len(data["segment_id"]) <= 32
    ):
        raise ValueError("segment_id must be 1-32 characters")
    rows = data.get("segment_scores")
    if rows is not None:
        if not isinstance(rows, (list, tuple)) or len(rows) > 8:
            raise ValueError("segment_scores must have at most 8 rows")
        for row in rows:
            if not isinstance(row, dict) or set(row) != {
                "segment_id",
                "percent_within",
                "median_offset",
                "offset_iqr",
                "scored_seconds",
                "goal_dwell_s",
                "error_unit",
                "eligible",
                "reason",
            }:
                raise ValueError("segment_scores must contain complete score rows")
            if row["scored_seconds"] is None or row["error_unit"] is None:
                raise ValueError("segment_scores requires scored_seconds and error_unit")
            if not isinstance(row["eligible"], bool):
                raise ValueError("segment_scores eligible must be a boolean")
            if row["reason"] is not None and not isinstance(row["reason"], str):
                raise ValueError("segment_scores reason must be a string or null")
            check_practice_details(row)
    if data.get("phrase_text") is not None and (
        not isinstance(data["phrase_text"], str) or len(data["phrase_text"]) > 500
    ):
        raise ValueError("phrase_text must be at most 500 characters")
    chain = [data.get(key) for key in ("chain_vowel", "chain_index", "chain_step")]
    if any(value is not None for value in chain):
        if any(value is None for value in chain):
            raise ValueError("chain_vowel, chain_index and chain_step must be set together")
        if not isinstance(chain[0], str) or not 1 <= len(chain[0]) <= 16:
            raise ValueError("chain_vowel must be 1-16 characters")
        if type(chain[1]) is not int or chain[1] < 1:
            raise ValueError("chain_index must be a positive integer")
        if type(chain[2]) is not int or not 1 <= chain[2] <= 5:
            raise ValueError("chain_step must be an integer between 1 and 5")
