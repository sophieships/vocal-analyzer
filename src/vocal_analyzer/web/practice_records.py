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
import math
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock

from vocal_analyzer.storage.atomic import atomic_write_text, locked_file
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

    def __post_init__(self) -> None:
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


def get_practice_path() -> Path:
    return DEFAULT_DATA_ROOT / PRACTICE_FILENAME


def _persist_records(path: Path, records: list[PracticeRecord]) -> None:
    """Crash-safely replace the complete practice-record list."""
    atomic_write_text(path, json.dumps([record.to_dict() for record in records], indent=2) + "\n")


def _coerce(record: dict[str, object]) -> PracticeRecord | None:
    """Build a record from a raw dict, logging and dropping anything malformed."""
    # The target band is an all-or-nothing pair: if either edge coerces to
    # None (corrupt/non-finite), drop BOTH so one bad edge costs the band —
    # not the whole record via __post_init__'s "set together" check.
    target_low = _opt_float(record.get("target_low"))
    target_high = _opt_float(record.get("target_high"))
    if (target_low is None) != (target_high is None):
        logger.warning("Dropping half-corrupt practice target band on record %r.", record.get("id"))
        target_low = target_high = None
    try:
        return PracticeRecord(
            id=str(record["id"]),
            timestamp=str(record["timestamp"]),
            duration_seconds=_req_float(record["duration_seconds"]),
            percent_in_target=_opt_float(record.get("percent_in_target")),
            exercise=(None if record.get("exercise") is None else str(record["exercise"])),
            exercise_id=None if record.get("exercise_id") is None else str(record["exercise_id"]),
            exercise_adherence=_opt_float(record.get("exercise_adherence")),
            dispersion_estimator=(
                None if record.get("dispersion_estimator") is None
                else str(record["dispersion_estimator"])
            ),
            retention_dropped_count=_opt_int(record.get("retention_dropped_count")) or 0,
            median_pitch_hz=_opt_float(record.get("median_pitch_hz")),
            median_dispersion_hz=_opt_float(record.get("median_dispersion_hz")),
            target_low=target_low,
            target_high=target_high,
            session_id=(None if record.get("session_id") is None else str(record["session_id"])),
            self_rating=_opt_rating(record.get("self_rating")),
            feedback_mode=(
                None if record.get("feedback_mode") is None else str(record["feedback_mode"])
            ),
            stage_kind=(None if record.get("stage_kind") is None else str(record["stage_kind"])),
            plan_id=(None if record.get("plan_id") is None else str(record["plan_id"])),
        )
    except (KeyError, TypeError, ValueError) as exc:
        logger.warning("Ignoring malformed practice record %r (%s).", record.get("id"), exc)
        return None


def _opt_float(value: object) -> float | None:
    """Coerce an optional float field; unparseable AND non-finite values drop
    to None. ``json.loads`` accepts bare ``Infinity``/``NaN``, and without the
    finiteness guard an inf band edge kills the whole record in
    ``__post_init__``'s ordering check while a NaN one sneaks PAST it (NaN
    comparisons are False) into practice-logic.ts, which assumes real numbers."""
    if value is None:
        return None
    try:
        numeric = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return numeric if math.isfinite(numeric) else None


def _opt_int(value: object) -> int | None:
    """Coerce an optional integer field.

    Bools and unparseable/non-integral values drop to None (a corrupt bool must
    not pass the 1-5 range check as 1, and 4.7 is not a rating anyone gave);
    integer-valued floats and integer strings coerce — both are honest JSON
    round-trip artifacts of an integer. Non-finite floats (``json.loads``
    accepts ``Infinity``/``NaN``) drop to None instead of raising OverflowError
    out of the tolerant loader.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value) if math.isfinite(value) and value.is_integer() else None
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _opt_rating(value: object) -> int | None:
    """A load-path self-rating: coerce, then null anything outside the 1-5 dot
    scale so one corrupt field costs the field, not the whole record (the
    target band gets the same treatment — as a pair — via ``_opt_float`` plus
    ``_coerce``'s band unit-drop). The write path still rejects out-of-range
    ratings loudly (``PracticeRecord.__post_init__`` + the DTO's ``ge=1, le=5``)."""
    rating = _opt_int(value)
    if rating is not None and not 1 <= rating <= 5:
        logger.warning("Nulling out-of-range practice self_rating %r on load.", value)
        return None
    return rating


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
)


def _same_payload(a: PracticeRecord, b: PracticeRecord) -> bool:
    """Whether two records carry the same client-supplied summary (id/timestamp
    aside) — used to tell an honest retry from an id collision before the no-op."""
    return all(getattr(a, f) == getattr(b, f) for f in _PAYLOAD_FIELDS)


def load_practice_records(path: Path | None = None) -> list[PracticeRecord]:
    """Load all records (newest first), tolerating a missing/malformed file."""
    records_path = path or get_practice_path()
    if not records_path.exists():
        return []
    try:
        data = json.loads(records_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("Failed to read %s (%s); ignoring.", records_path, exc)
        return []
    if not isinstance(data, list):
        logger.warning("Practice records file %s is not a list; ignoring.", records_path)
        return []
    return _records_from_entries(data, records_path)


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


def _load_entries_for_write(records_path: Path) -> list[object]:
    """Raw entries of the file a write is about to replace.

    A read error (EACCES, EIO) propagates so the caller refuses the write and
    the file stays as it is. A file that does not decode or parse, or whose top
    level is not a list, is renamed to ``<name>.corrupt-<UTC timestamp>`` so the
    rewrite cannot destroy the history it holds.
    """
    try:
        body = records_path.read_bytes()
    except FileNotFoundError:
        return []
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        data = None
    if isinstance(data, list):
        return data
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    aside = records_path.with_name(f"{records_path.name}.corrupt-{stamp}")
    os.replace(records_path, aside)
    logger.warning("Could not parse %s; moved it to %s.", records_path, aside)
    return []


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
        entries = _load_entries_for_write(records_path)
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
    timestamp: str,
    path: Path | None = None,
    record_id: str | None = None,
) -> PracticeRecord:
    """Append a practice record under a lock, capping the file at MAX_RECORDS.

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
    )
    with _locked(records_path):
        existing = _records_from_entries(_load_entries_for_write(records_path), records_path)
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
                    return stored
        dropped = max(0, len(existing) + 1 - MAX_RECORDS)
        if dropped:
            logger.warning(
                "Practice retention limit %d drops %d oldest records.", MAX_RECORDS, dropped
            )
            record = replace(record, retention_dropped_count=dropped)
        existing.insert(0, record)
        trimmed = existing[:MAX_RECORDS]
        _persist_records(records_path, trimmed)
    return record
