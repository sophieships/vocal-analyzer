"""Lightweight practice records (decision #10, amended).

A practice record is NOT a full analysis session: it captures only a tiny
summary — timestamp, exercise, duration, % of time in the target band, median
pitch + dispersion, and the target band used — so it can surface on Home as its
own type without entering the analysis-session continuity baseline / benchmarks.
Saving a take can additionally run the full analysis on its audio; the record
then carries that session's id (``session_id``) so the UI can link the two,
while the record itself stays a lightweight summary.

Stored as a JSON list in the platform *data* dir (alongside the job store, not
the config). Reads are tolerant; the lock-guarded writes load strictly and move
an unparseable file aside before replacing it.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Lock
from typing import Any

from vocal_analyzer.exercises.models import ErrorUnit
from vocal_analyzer.exercises.take_context import TakeContext
from vocal_analyzer.models.coercion import opt_float, opt_int, opt_rating, opt_str
from vocal_analyzer.storage.atomic import (
    atomic_write_text,
    locked_file,
)
from vocal_analyzer.storage.jobs import Job
from vocal_analyzer.storage.json_records import read_json_list, read_json_list_for_write
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT
from vocal_analyzer.web.practice_record import PracticeRecord, check_practice_details

logger = logging.getLogger(__name__)

PRACTICE_FILENAME = "practice_records.json"
MAX_RECORDS = 500  # cap so the file can't grow unbounded
_WRITE_LOCK = Lock()


class PracticeRecordConflictError(Exception):
    """A ``record_id`` already stored was sent again with a different take."""

    def __init__(self, record_id: str) -> None:
        super().__init__(f"practice record {record_id} already holds a different take")
        self.record_id = record_id


class PracticeRecordDeletedError(Exception):
    """A delayed save tried to recreate a committed deletion."""


class PracticeHistoryUnreadableError(RuntimeError):
    """Deletion history must be restored before practice records can change."""


def _deleted_ids(records_path: Path) -> tuple[Path, list[str]]:
    path = records_path.with_name("practice_deleted_ids.json")
    try:
        ids = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        if not isinstance(ids, list) or not all(isinstance(value, str) for value in ids):
            raise ValueError("Invalid deletion history")
    except (ValueError, OSError) as exc:
        raise PracticeHistoryUnreadableError(
            "Practice deletion history (practice_deleted_ids.json in the data folder) "
            "could not be read. Restore it before changing practice records; removing it "
            "lets deleted practice records be saved again."
        ) from exc
    return path, ids


def get_practice_path() -> Path:
    return DEFAULT_DATA_ROOT / PRACTICE_FILENAME


@dataclass(frozen=True)
class _StoredRow:
    """A loaded record beside the entry it was read from.

    Writes put the entry back as it was read, so a ``context`` or
    ``segment_scores`` this build cannot validate (one written by a later
    version, say) lists as null and still survives every later save or delete.
    """

    record: PracticeRecord
    entry: dict[str, Any]

    def writable_entry(self) -> dict[str, Any]:
        """The entry as read, unless Python's reader let a bare NaN or Infinity through."""
        try:
            json.dumps(self.entry, allow_nan=False)
        except ValueError:
            logger.warning(
                "Rewriting practice record %r without its non-finite values.", self.record.id
            )
            return self.record.to_dict()
        return self.entry


def _persist_entries(path: Path, entries: list[dict[str, Any]]) -> None:
    """Crash-safely replace the complete practice-record list."""
    atomic_write_text(path, json.dumps(entries, indent=2, allow_nan=False) + "\n")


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
    details["phrase_text"] = phrase if phrase is None or len(phrase) <= 500 else None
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
            retention_dropped_count=opt_int(record.get("retention_dropped_count")) or 0,
            median_pitch_hz=opt_float(record.get("median_pitch_hz")),
            median_dispersion_hz=opt_float(record.get("median_dispersion_hz")),
            target_low=target_low,
            target_high=target_high,
            session_id=opt_str(record.get("session_id")),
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
# legitimately differs between a save and its retry) and ``session_id`` (the
# held analysis can expire between attempts, so a retry may post it as null).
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
    "self_rating",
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
    """Whether ``retry`` carries the stored take, whatever analysis it links to:
    an honest retry, as opposed to an id reused for a different take."""
    return all(getattr(stored, f) == getattr(retry, f) for f in _PAYLOAD_FIELDS)


def _analysis_of(
    stored: PracticeRecord, session_id: str, get_job: Callable[[str], Job | None] | None
) -> bool:
    """Whether ``session_id`` names an analysis made for the stored take, so a
    retry naming it is honest."""
    analysis = get_job(session_id) if get_job else None
    return analysis is not None and analysis.input.get("record_id") == stored.id


def load_practice_records(path: Path | None = None) -> list[PracticeRecord]:
    """Load all records (newest first), tolerating a missing/malformed file."""
    records_path = path or get_practice_path()
    rows = _stored_rows(read_json_list(records_path, label="Practice records"), records_path)
    return [row.record for row in rows]


def _stored_rows(data: list[object], records_path: Path) -> list[_StoredRow]:
    rows: list[_StoredRow] = []
    for raw in data:
        if not isinstance(raw, dict):
            logger.warning("Ignoring non-object practice entry in %s.", records_path)
            continue
        coerced = _coerce(raw)
        if coerced is not None:
            rows.append(_StoredRow(coerced, raw))
    rows.sort(key=lambda row: row.record.timestamp, reverse=True)
    return rows


@contextmanager
def _locked(records_path: Path) -> Iterator[None]:
    # OS-level exclusive locking now goes through storage.atomic.locked_file,
    # which is cross-platform (POSIX flock + Windows msvcrt) instead of the
    # POSIX-only flock this open-coded before. The module's in-process
    # ``_WRITE_LOCK`` is retained as the outer guard so this module's
    # serialization contract is unchanged. Both produce the same sibling
    # ``practice_records.json.lock`` file, so no on-disk artifact changes.
    with _WRITE_LOCK, locked_file(records_path):
        yield


def delete_practice_record(record_id: str, path: Path | None = None) -> bool:
    """Remove one record by id under the write lock.

    Returns whether a record was actually removed, so the API can answer 404
    honestly for unknown ids. A missing file is just "nothing to delete". An
    unreadable deletion history refuses every delete, known id or not.
    """
    records_path = path or get_practice_path()
    with _locked(records_path):
        deleted_path, ids = _deleted_ids(records_path)
        entries = read_json_list_for_write(records_path)
        existing = _stored_rows(entries, records_path)
        kept = [row for row in existing if row.record.id != record_id]
        if len(kept) == len(existing):
            return False
        # The rewrite persists the tolerant-load view: entries _coerce dropped
        # as malformed disappear with it. They were already invisible (and
        # logged) on every read, but say so before the first destructive
        # rewrite makes it permanent.
        dropped = len(entries) - len(existing)
        if dropped:
            logger.warning(
                "Rewriting %s drops %d malformed entr%s alongside record %s.",
                records_path,
                dropped,
                "y" if dropped == 1 else "ies",
                record_id,
            )
        if record_id not in ids:
            ids.append(record_id)
            atomic_write_text(deleted_path, json.dumps(ids, allow_nan=False))
        _persist_entries(records_path, [row.writable_entry() for row in kept])
    return True


def append_practice_record(
    *,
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
    session_id: str | None = None,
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
    record_id: str | None = None,
    get_job: Callable[[str], Job | None] | None = None,
) -> tuple[PracticeRecord, bool]:
    """Return (stored record, created) after an append capped at MAX_RECORDS.

    Retries preserve the first summary. A missing analysis link can be repaired
    with an existing analysis for the same take while holding the record write lock.
    """
    records_path = path or get_practice_path()
    # A take context names the record it belongs to, so it supplies a missing id.
    if context is not None:
        if record_id and record_id != context.record_id:
            raise ValueError(
                f"record_id {record_id} does not match context.record_id {context.record_id}"
            )
        record_id = context.record_id
    record = PracticeRecord(
        id=record_id or uuid.uuid4().hex[:12],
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
        session_id=session_id,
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
    with _locked(records_path):
        _, deleted = _deleted_ids(records_path)
        if record.id in deleted:
            raise PracticeRecordDeletedError("This practice record was deleted.")
        existing = _stored_rows(read_json_list_for_write(records_path), records_path)
        # Dedupe inside the lock so the existence check and the write are one
        # atomic step — two concurrent retries can't both miss and both write.
        # Guard on truthiness (not `is not None`) so an empty id falls through to
        # the server-minted path above rather than scanning for an id that the
        # `record_id or uuid...` fallback never actually stored.
        if record_id:
            for stored in (row.record for row in existing):
                if stored.id == record_id:
                    # A retry of a lost response carries the same take; a different
                    # take under the same id is a second take that would vanish.
                    if not _same_take(stored, record):
                        raise PracticeRecordConflictError(record_id)
                    if session_id is None or session_id == stored.session_id:
                        return stored, False
                    if not _analysis_of(stored, session_id, get_job):
                        raise PracticeRecordConflictError(record_id)
                    # The stored link wins while its analysis exists; a retry
                    # repairs only a dead link.
                    if stored.session_id and get_job and get_job(stored.session_id):
                        return stored, False
                    repaired = replace(stored, session_id=session_id)
                    # Only the link changes: every stored entry is written back as read.
                    _persist_entries(
                        records_path,
                        [
                            {**row.writable_entry(), "session_id": session_id}
                            if row.record.id == record_id
                            else row.writable_entry()
                            for row in existing
                        ],
                    )
                    return repaired, False
        dropped = max(0, len(existing) + 1 - MAX_RECORDS)
        if dropped:
            logger.warning(
                "Practice retention limit %d drops %d oldest records.", MAX_RECORDS, dropped
            )
            record = replace(record, retention_dropped_count=dropped)
        entries = [record.to_dict(), *(row.writable_entry() for row in existing)]
        _persist_entries(records_path, entries[:MAX_RECORDS])
    return record, True
