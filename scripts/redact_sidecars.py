"""Write redacted copies of a data folder's job blobs as test fixtures (ADR 0003 point 5).

Reads ``DATA_DIR/jobs/<id>/job.json`` and, where the job has one, its
``result.json``, and writes ``OUT_DIR/<group>/<id>/job.json`` and
``OUT_DIR/<group>/<id>/result.json.xz``. ``<group>`` is ``keys-<n>``, ``n`` being the
number of top-level keys in the result, or ``json-only`` for a job without a
result. The result is xz-compressed because the largest stored results are
15 MB of JSON.

Two steps, in this order:

1. Dates. Every ISO 8601 date-time or date inside any string, whole value or
   embedded in text, moves by one offset: the one that puts the earliest of them in
   the whole folder on 2020-01-01T00:00:00 UTC. Order and intervals between
   recordings are kept; the dates they were made are not. A date-time without a
   UTC offset is read as UTC and a date as its UTC midnight. Each keeps its own
   format (offset suffix or ``Z``, the number of fractional digits).
2. Strings. A string is kept only when its key path is listed in
   ``redact_sidecars_kept_paths.txt``: enum codes, versions, identifiers,
   timestamps and text the app generates. Every other string, including any at a
   path the list does not know, becomes a run of ``x`` of the same length.

Keys, numbers, booleans and nulls are kept, and both files are written as the job
store writes them (``indent=2``, ``sort_keys=True``). The offset depends only on the
folder's content, so a rerun on the same folder writes the same bytes; redact
fixtures that must share one timeline from one folder. Prints a summary per group.
"""

from __future__ import annotations

import argparse
import json
import lzma
import re
from collections import Counter
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

KEPT_PATHS_FILE = Path(__file__).with_name("redact_sidecars_kept_paths.txt")
SHIFTED_EPOCH = datetime(2020, 1, 1, tzinfo=UTC)
_DATE = re.compile(
    r"(?<![\d-])(?P<date>(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01]))"
    r"(?:T(?P<clock>\d{2}:\d{2}:\d{2})(?:\.(?P<fraction>\d{1,6}))?(?P<zone>Z|[+-]\d{2}:\d{2})?)?"
    r"(?!\d)"
)


def kept_paths() -> frozenset[str]:
    lines = KEPT_PATHS_FILE.read_text().splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def _parse(match: re.Match[str]) -> datetime:
    """The moment a date match names, in its own zone; a date is its UTC midnight."""
    if match["clock"] is None:
        return datetime.combine(date.fromisoformat(match["date"]), datetime.min.time(), UTC)
    fraction = (match["fraction"] or "").ljust(6, "0")
    zone = (match["zone"] or "").replace("Z", "+00:00")
    return datetime.fromisoformat(f"{match['date']}T{match['clock']}.{fraction}{zone}")


def _moment(match: re.Match[str]) -> datetime:
    moment = _parse(match)
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def _shift_match(match: re.Match[str], offset: timedelta) -> str:
    moment = _parse(match) + offset
    if match["clock"] is None:
        return moment.date().isoformat()
    fraction = match["fraction"]
    digits = f".{moment.microsecond:06d}"[: len(fraction) + 1] if fraction else ""
    return f"{moment:%Y-%m-%dT%H:%M:%S}{digits}{match['zone'] or ''}"


def shift_dates(value: Any, offset: timedelta) -> Any:
    """Return ``value`` with every date and date-time inside its strings moved by ``offset``."""
    if isinstance(value, str):
        return _DATE.sub(lambda match: _shift_match(match, offset), value)
    if isinstance(value, list):
        return [shift_dates(item, offset) for item in value]
    if isinstance(value, dict):
        return {key: shift_dates(item, offset) for key, item in value.items()}
    return value


def redact(value: Any, kept: frozenset[str], path: str = "") -> Any:
    """Return ``value`` with every string whose key path is not in ``kept`` blanked."""
    if isinstance(value, str):
        return value if path in kept else "x" * len(value)
    if isinstance(value, list):
        return [redact(item, kept, f"{path}[]") for item in value]
    if isinstance(value, dict):
        return {
            key: redact(item, kept, f"{path}.{key}" if path else key) for key, item in value.items()
        }
    return value


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)
    elif isinstance(value, dict):
        for item in value.values():
            yield from _strings(item)


def _blobs(data_dir: Path) -> Iterator[tuple[Path, Any, Any]]:
    for job_path in sorted((data_dir / "jobs").glob("*/job.json")):
        result_path = job_path.with_name("result.json")
        result = json.loads(result_path.read_text()) if result_path.exists() else None
        yield job_path, json.loads(job_path.read_text()), result


def date_offset(data_dir: Path) -> timedelta:
    """The offset that moves the folder's earliest date or date-time to ``SHIFTED_EPOCH``."""
    earliest = min(
        (
            _moment(match)
            for _, job, result in _blobs(data_dir)
            for text in _strings([job, result])
            for match in _DATE.finditer(text)
        ),
        default=SHIFTED_EPOCH,
    )
    return SHIFTED_EPOCH - earliest


def _serialize(payload: Any) -> str:
    return json.dumps(payload, indent=2, sort_keys=True)


def redact_data_dir(data_dir: Path, out_dir: Path) -> Counter[str]:
    """Write the redacted fixtures; return how many jobs went into each group."""
    groups: Counter[str] = Counter()
    kept = kept_paths()
    offset = date_offset(data_dir)
    for job_path, stored_job, stored_result in _blobs(data_dir):
        group = "json-only" if stored_result is None else f"keys-{len(stored_result)}"
        target = out_dir / group / job_path.parent.name
        target.mkdir(parents=True, exist_ok=True)
        (target / "job.json").write_text(_serialize(redact(shift_dates(stored_job, offset), kept)))
        if stored_result is not None:
            result = redact(shift_dates(stored_result, offset), kept)
            (target / "result.json.xz").write_bytes(
                lzma.compress(_serialize(result).encode(), preset=9)
            )
        groups[group] += 1
    return groups


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("data_dir", type=Path, help="a data folder holding jobs/<id>/job.json")
    parser.add_argument("out_dir", type=Path, help="where the redacted fixtures go")
    args = parser.parse_args()
    groups = redact_data_dir(args.data_dir, args.out_dir)
    for group, count in sorted(groups.items()):
        print(f"{group}: {count} job(s)")
    print(f"{sum(groups.values())} job(s) written to {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
