"""Lightweight practice records.

A practice record is NOT a full analysis session: it captures only a tiny
summary — timestamp, exercise, duration, % of time in the target band, median
pitch + dispersion, and the target band used — so it can surface on Progress as its
own type without entering the analysis-session continuity baseline / benchmarks.
Saving a take can additionally run the full analysis on its audio. The record
stores no analysis id: its analysis is the one whose ``record_id`` is the
record's id (``JobStore.analyses_by_record``).

Stored in ``practice.db`` in the platform *data* dir (``storage/practice_db.py``
owns the file). Reads are tolerant: a stored entry this build cannot coerce is
logged and left out of the list, and stays stored as it was written.
"""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.exercises.take_context import TakeContext
from vocal_analyzer.models.coercion import opt_float, opt_int, opt_rating, opt_str
from vocal_analyzer.storage import practice_db
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT
from vocal_analyzer.web.practice_record import (
    PHRASE_TEXT_MAX_LENGTH,
    PracticeRecord,
    check_practice_details,
)

logger = logging.getLogger(__name__)


class PracticeRecordConflictError(Exception):
    """A ``record_id`` already stored was sent again with a different take."""

    def __init__(self, record_id: str) -> None:
        super().__init__(f"practice record {record_id} already holds a different take")
        self.record_id = record_id


class PracticeRecordDeletedError(Exception):
    """A delayed save tried to recreate a committed deletion."""


def deleted_practice_record_ids(path: Path | None = None) -> list[str]:
    """The ids of deleted practice records."""
    with practice_db.practice_db(path or get_practice_path()) as conn:
        return practice_db.deleted_ids(conn)


def get_practice_path() -> Path:
    return DEFAULT_DATA_ROOT / practice_db.PRACTICE_DB_FILENAME


def _coerce_details(record: dict[str, Any]) -> dict[str, Any]:
    details: dict[str, Any] = {}
    unit = record.get("error_unit")
    details["error_unit"] = unit if unit in ("hz", "cents") else None
    value: Any
    for name in ("median_offset", "offset_iqr", "scored_seconds"):
        value = opt_float(record.get(name))
        if value is not None and (
            (name != "median_offset" and value < 0)
            or (name != "scored_seconds" and details["error_unit"] is None)
        ):
            logger.warning("Nulling invalid %s on practice record %r.", name, record.get("id"))
            value = None
        details[name] = value
    phrase = opt_str(record.get("phrase_text"))
    details["phrase_text"] = (
        phrase if phrase is None or len(phrase) <= PHRASE_TEXT_MAX_LENGTH else None
    )
    chain = {
        "chain_vowel": opt_str(record.get("chain_vowel")),
        "chain_index": opt_int(record.get("chain_index")),
        "chain_step": opt_int(record.get("chain_step")),
    }
    try:
        check_practice_details(chain)
    except ValueError as exc:
        logger.warning("Nulling invalid chain on practice record %r (%s).", record.get("id"), exc)
        chain = dict.fromkeys(chain)
    details.update(chain)
    for name in ("context", "segment_scores"):
        value = record.get(name)
        try:
            if value is not None:
                if name == "context":
                    value = TakeContext.from_dict(value)
                else:
                    json.dumps(value, allow_nan=False)
                    check_practice_details({name: value})
                    value = tuple(value)
        except (TypeError, ValueError) as exc:
            logger.warning(
                "Nulling invalid %s on practice record %r (%s).", name, record.get("id"), exc
            )
            value = None
        details[name] = value
    return details


def _coerce(record: dict[str, Any]) -> PracticeRecord | None:
    """Build a record from a raw dict, logging and dropping anything malformed."""
    # The target band is an all-or-nothing pair: if either edge coerces to
    # None (corrupt/non-finite), drop BOTH so one bad edge costs the band —
    # not the whole record via __post_init__'s "set together" check.
    target_low = opt_float(record.get("target_low"))
    target_high = opt_float(record.get("target_high"))
    if (target_low is None) != (target_high is None):
        logger.warning("Dropping half-corrupt practice target band on record %r.", record.get("id"))
        target_low = target_high = None
    try:
        return PracticeRecord(
            id=str(record["id"]),
            timestamp=str(record["timestamp"]),
            duration_seconds=_req_float(record["duration_seconds"]),
            percent_in_target=opt_float(record.get("percent_in_target")),
            exercise=opt_str(record.get("exercise")),
            exercise_id=opt_str(record.get("exercise_id")),
            exercise_adherence=opt_float(record.get("exercise_adherence")),
            dispersion_estimator=opt_str(record.get("dispersion_estimator")),
            median_pitch_hz=opt_float(record.get("median_pitch_hz")),
            median_dispersion_hz=opt_float(record.get("median_dispersion_hz")),
            target_low=target_low,
            target_high=target_high,
            self_rating=opt_rating(record.get("self_rating"), field="practice self_rating"),
            feedback_mode=opt_str(record.get("feedback_mode")),
            stage_kind=opt_str(record.get("stage_kind")),
            plan_id=opt_str(record.get("plan_id")),
            **_coerce_details(record),
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Ignoring malformed practice record %r (%s).", record.get("id"), exc)
        return None


def _req_float(value: object) -> float:
    """Coerce a required raw field to float; non-numeric input raises, and the
    caller's ``except`` drops the malformed record."""
    return float(value)  # type: ignore[arg-type]


# Client-supplied take fields. Excludes ``id`` (identical by construction on
# the dedupe path), ``timestamp`` (server-stamped per attempt, so it
# legitimately differs between a save and its retry) and ``self_rating`` (the
# person can rate the take again before retrying a Save that failed half-way).
_PAYLOAD_FIELDS = (
    "duration_seconds",
    "percent_in_target",
    "exercise",
    "exercise_id",
    "exercise_adherence",
    "dispersion_estimator",
    "median_pitch_hz",
    "median_dispersion_hz",
    "target_low",
    "target_high",
    "feedback_mode",
    "stage_kind",
    "plan_id",
    "error_unit",
    "median_offset",
    "offset_iqr",
    "scored_seconds",
    "segment_scores",
    "phrase_text",
    "chain_vowel",
    "chain_index",
    "chain_step",
    "context",
)


def _same_take(stored: PracticeRecord, retry: PracticeRecord) -> bool:
    """Whether ``retry`` carries the stored take: an honest retry, as opposed to
    an id reused for a different take."""
    return all(getattr(stored, f) == getattr(retry, f) for f in _PAYLOAD_FIELDS)


def load_practice_records(path: Path | None = None) -> list[PracticeRecord]:
    """Load all records (newest first), leaving out entries that cannot be coerced."""
    with practice_db.practice_db(path or get_practice_path()) as conn:
        stored = practice_db.entries(conn)
    return [record for record in map(_coerce, stored) if record is not None]


def delete_practice_record(record_id: str, path: Path | None = None) -> bool:
    """Remove one record by id and write its tombstone in one transaction.

    Returns whether a record was removed, so the API can answer 404 for unknown ids.
    """
    with practice_db.practice_db(path or get_practice_path(), write=True) as conn:
        return practice_db.delete(conn, record_id)


def append_practice_record(
    *,
    record_id: str,
    duration_seconds: float,
    percent_in_target: float | None,
    exercise: str | None = None,
    exercise_id: str | None = None,
    exercise_adherence: float | None = None,
    dispersion_estimator: str | None = None,
    median_pitch_hz: float | None = None,
    median_dispersion_hz: float | None = None,
    target_low: float | None = None,
    target_high: float | None = None,
    self_rating: int | None = None,
    feedback_mode: str | None = None,
    stage_kind: str | None = None,
    plan_id: str | None = None,
    error_unit: ErrorUnit | None = None,
    median_offset: float | None = None,
    offset_iqr: float | None = None,
    scored_seconds: float | None = None,
    segment_scores: tuple[dict[str, Any], ...] | None = None,
    phrase_text: str | None = None,
    chain_vowel: str | None = None,
    chain_index: int | None = None,
    chain_step: int | None = None,
    context: TakeContext | None = None,
    timestamp: str,
    path: Path | None = None,
) -> tuple[PracticeRecord, bool]:
    """Return (stored record, created). A retry returns the first summary, with the
    rating the retry carries."""
    records_path = path or get_practice_path()
    if context is not None and record_id != context.record_id:
        raise ValueError(
            f"record_id {record_id} does not match context.record_id {context.record_id}"
        )
    record = PracticeRecord(
        id=record_id,
        timestamp=timestamp,
        duration_seconds=float(duration_seconds),
        percent_in_target=None if percent_in_target is None else float(percent_in_target),
        exercise=exercise,
        exercise_id=exercise_id,
        exercise_adherence=exercise_adherence,
        dispersion_estimator=dispersion_estimator,
        median_pitch_hz=median_pitch_hz,
        median_dispersion_hz=median_dispersion_hz,
        target_low=target_low,
        target_high=target_high,
        self_rating=self_rating,
        feedback_mode=feedback_mode,
        stage_kind=stage_kind,
        plan_id=plan_id,
        error_unit=error_unit,
        median_offset=median_offset,
        offset_iqr=offset_iqr,
        scored_seconds=scored_seconds,
        segment_scores=segment_scores,
        phrase_text=phrase_text,
        chain_vowel=chain_vowel,
        chain_index=chain_index,
        chain_step=chain_step,
        context=context,
    )
    with practice_db.practice_db(records_path, write=True) as conn:
        if practice_db.is_deleted(conn, record.id):
            raise PracticeRecordDeletedError("This practice record was deleted.")
        stored_entry = practice_db.entry(conn, record_id)
        stored = None if stored_entry is None else _coerce(stored_entry)
        if stored_entry is not None and stored is not None:
            # A retry of a lost response carries the same take; a different
            # take under the same id is a second take that would vanish.
            if not _same_take(stored, record):
                raise PracticeRecordConflictError(record_id)
            if stored.self_rating != record.self_rating:
                stored = replace(stored, self_rating=record.self_rating)
                practice_db.put(conn, stored.id, stored.timestamp, stored.to_dict())
            return stored, False
        # An entry this build cannot coerce is replaced by the new take.
        practice_db.put(conn, record.id, record.timestamp, record.to_dict())
    return record, True


def coerce_practice_record(value: dict[str, Any]) -> PracticeRecord | None:
    """A record from a backup's stored value, or ``None`` when it is malformed."""
    return _coerce(value)


def practice_record_ids_taken(ids: list[str], path: Path | None = None) -> set[str]:
    """Which of ``ids`` are stored or were deleted (a restore adds neither)."""
    with practice_db.practice_db(path or get_practice_path()) as conn:
        return {
            record_id
            for record_id in ids
            if practice_db.entry(conn, record_id) is not None
            or practice_db.is_deleted(conn, record_id)
        }


def add_restored_practice_records(
    records: list[PracticeRecord], path: Path | None = None
) -> list[str]:
    """Store each record whose id is neither stored nor deleted, in one transaction, and
    return the ids stored."""
    added: list[str] = []
    with practice_db.practice_db(path or get_practice_path(), write=True) as conn:
        for record in records:
            if practice_db.entry(conn, record.id) is None and not practice_db.is_deleted(
                conn, record.id
            ):
                practice_db.put(conn, record.id, record.timestamp, record.to_dict())
                added.append(record.id)
    return added


def remove_restored_practice_records(ids: tuple[str, ...], path: Path | None = None) -> int:
    """Remove records a restore added, without tombstones; returns how many were removed."""
    with practice_db.practice_db(path or get_practice_path(), write=True) as conn:
        return sum(practice_db.remove(conn, record_id) for record_id in ids)
