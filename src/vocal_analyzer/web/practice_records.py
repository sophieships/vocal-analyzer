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
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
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
from vocal_analyzer.storage.json_records import read_json_list, read_json_list_for_write
from vocal_analyzer.storage.paths import DEFAULT_DATA_ROOT

logger = logging.getLogger(__name__)

PRACTICE_FILENAME = "practice_records.json"
MAX_RECORDS = 500  # cap so the file can't grow unbounded
_WRITE_LOCK = Lock()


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


def get_practice_path() -> Path:
    return DEFAULT_DATA_ROOT / PRACTICE_FILENAME


def _persist_records(path: Path, records: list[PracticeRecord]) -> None:
    """Crash-safely replace the complete practice-record list."""
    atomic_write_text(
        path, json.dumps([record.to_dict() for record in records], indent=2, allow_nan=False) + "\n"
    )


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


# Client-supplied payload fields. Excludes ``id`` (identical by construction on
# the dedupe path) and ``timestamp`` (server-stamped per attempt, so it
# legitimately differs between a save and its retry) — comparing those would
# flag every honest retry as a divergence.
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
    "session_id",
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


def _same_payload(a: PracticeRecord, b: PracticeRecord) -> bool:
    """Whether two records carry the same client-supplied summary (id/timestamp
    aside) — used to tell an honest retry from an id collision before the no-op."""
    return all(getattr(a, f) == getattr(b, f) for f in _PAYLOAD_FIELDS)


def load_practice_records(path: Path | None = None) -> list[PracticeRecord]:
    """Load all records (newest first), tolerating a missing/malformed file."""
    records_path = path or get_practice_path()
    return _records_from_entries(
        read_json_list(records_path, label="Practice records"), records_path
    )


def _records_from_entries(data: list[object], records_path: Path) -> list[PracticeRecord]:
    records: list[PracticeRecord] = []
    for raw in data:
        if not isinstance(raw, dict):
            logger.warning("Ignoring non-object practice entry in %s.", records_path)
            continue
        coerced = _coerce(raw)
        if coerced is not None:
            records.append(coerced)
    records.sort(key=lambda r: r.timestamp, reverse=True)
    return records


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
    honestly for unknown ids. A missing file is just "nothing to delete".
    """
    records_path = path or get_practice_path()
    with _locked(records_path):
        entries = read_json_list_for_write(records_path)
        existing = _records_from_entries(entries, records_path)
        kept = [r for r in existing if r.id != record_id]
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
        _persist_records(records_path, kept)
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
) -> tuple[PracticeRecord, bool]:
    """Return (stored record, created) after an append capped at MAX_RECORDS.

    When a non-empty ``record_id`` is supplied and a record with that id already
    exists, the append is a no-op that returns the stored record unchanged. This
    makes a retried Save idempotent: a lost POST response that the client
    re-sends with the same client-minted id can never duplicate the row (issue
    #341). The dedupe keys on the id alone and keeps the first write verbatim, so
    a retry that resolved its session link differently (e.g. the held take
    expired between attempts, so the retry carries ``session_id=None``) cannot
    blank the originally-linked record.

    First-write-wins means an id reused by a *different* recap would be discarded.
    Client ids are collision-free UUIDs, so that is misuse, not a retry — it is
    logged (never silently dropped) so a vanished-but-"saved" session is
    debuggable. The dedupe scan only sees the retained ``MAX_RECORDS`` window; a
    retry delayed past that many newer saves would not find its id and re-append,
    but a real network-blip retry lands within seconds, far inside the window.
    """
    records_path = path or get_practice_path()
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
        existing = _records_from_entries(read_json_list_for_write(records_path), records_path)
        # Dedupe inside the lock so the existence check and the write are one
        # atomic step — two concurrent retries can't both miss and both write.
        # Guard on truthiness (not `is not None`) so an empty id falls through to
        # the server-minted path above rather than scanning for an id that the
        # `record_id or uuid...` fallback never actually stored.
        if record_id:
            for stored in existing:
                if stored.id == record_id:
                    if not _same_payload(stored, record):
                        logger.warning(
                            "Practice record_id %s reused with a different payload; "
                            "keeping the first write and discarding the new one.",
                            record_id,
                        )
                    return stored, False
        dropped = max(0, len(existing) + 1 - MAX_RECORDS)
        if dropped:
            logger.warning(
                "Practice retention limit %d drops %d oldest records.", MAX_RECORDS, dropped
            )
            record = replace(record, retention_dropped_count=dropped)
        existing.insert(0, record)
        trimmed = existing[:MAX_RECORDS]
        _persist_records(records_path, trimmed)
    return record, True
