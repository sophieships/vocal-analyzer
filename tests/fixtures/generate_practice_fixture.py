"""Generate a duplicate-heavy practice-records fixture for manual Home checks.

The live Home surface has been showing a wall of dozens of near-identical
practice rows (including duplicate records). This script writes a
``practice_records.json`` in that shape so the grouped-activity clustering can
be exercised against realistic data — many takes of a few exercises across a
handful of days, with exact duplicates sprinkled in, and a mix of legacy
records and PR-A-shaped records (``self_rating`` / ``feedback_mode`` /
``stage_kind``) so B's tolerance of both shapes is exercised end-to-end.

Usage::

    uv run python tests/fixtures/generate_practice_fixture.py /path/to/practice_records.json

Writes at least 100 records. The file matches the shape the web API serves
(``GET /api/v1/practice-records`` -> ``{"items": [...]}``) is derived from the
same records. The file is a bare JSON list in the format older versions stored;
put it in the data folder and the app copies its records into ``practice.db``
when it starts (see ``storage/practice_db.py``).
"""

from __future__ import annotations

import json
import sys
from datetime import UTC, datetime, timedelta

EXERCISES = ["Humming glide", "Pitch stair", "Resonance hold", "Phrase read"]


def build_records(count: int = 120) -> list[dict[str, object]]:
    """Build `count` duplicate-heavy records across a few days and exercises."""
    base = datetime(2026, 7, 1, 9, 0, 0, tzinfo=UTC)
    records: list[dict[str, object]] = []
    for i in range(count):
        day = i % 6  # six practice days
        exercise = EXERCISES[i % len(EXERCISES)]
        # Every third record repeats the previous one verbatim (bar id/timestamp)
        # to mimic the duplicate rows seen in the wild — clustering must absorb
        # them as extra takes, not extra rows.
        is_dupe = i % 3 == 0 and records
        pct = 50 + (i % 5) * 6
        pitch = 165 + (day * 4) + (i % 3)
        timestamp = base + timedelta(days=day, minutes=i * 7)
        record: dict[str, object] = {
            "id": f"gen-{i:04d}",
            "timestamp": timestamp.isoformat().replace("+00:00", "Z"),
            "duration_seconds": 40 + (i % 4) * 10,
            "percent_in_target": float(pct),
            "exercise": exercise,
            "median_pitch_hz": float(pitch),
            "median_dispersion_hz": 1150.0 + (day * 15),
            "target_low": 165.0,
            "target_high": 255.0,
        }
        if is_dupe:
            prev = records[-1]
            record.update(
                {
                    "duration_seconds": prev["duration_seconds"],
                    "percent_in_target": prev["percent_in_target"],
                    "exercise": prev["exercise"],
                    "median_pitch_hz": prev["median_pitch_hz"],
                    "median_dispersion_hz": prev["median_dispersion_hz"],
                }
            )
        # Half the records carry PR-A's optional fields; the other half are
        # legacy-shaped (no such keys). B must tolerate both.
        if i % 2 == 0:
            record["self_rating"] = (i % 5) + 1
            record["feedback_mode"] = ["guide", "glance", "blind"][i % 3]
            record["stage_kind"] = ["warmup", "drill", "phrase", "carryover"][i % 4]
        records.append(record)
    return records


def main() -> None:
    if len(sys.argv) != 2:
        sys.stderr.write(
            "usage: generate_practice_fixture.py <output practice_records.json>\n"
        )
        raise SystemExit(2)
    out = sys.argv[1]
    records = build_records()
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2)
        fh.write("\n")
    sys.stdout.write(f"wrote {len(records)} practice records to {out}\n")


if __name__ == "__main__":
    main()
