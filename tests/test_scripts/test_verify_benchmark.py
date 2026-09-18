from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import verify_benchmark


def test_percentile_uses_nearest_rank() -> None:
    values = [4.0, 1.0, 3.0, 2.0]
    assert verify_benchmark.percentile(values, 0.50) == 2.0
    assert verify_benchmark.percentile(values, 0.95) == 4.0


def test_percentile_rejects_empty_input() -> None:
    with pytest.raises(ValueError, match="empty"):
        verify_benchmark.percentile([], 0.50)


def test_main_records_successful_non_pytest_lane(tmp_path: Path) -> None:
    output = tmp_path / "timings.ndjson"
    status = verify_benchmark.main(
        [
            "--runs",
            "2",
            "--lane",
            "noop",
            "--output",
            str(output),
            "--",
            "/usr/bin/true",
        ]
    )
    assert status == 0
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert [record["run_number"] for record in records] == [1, 2]
    assert all(record["exit_status"] == 0 for record in records)
    assert all(record["pytest"] is None for record in records)
    assert all("may not invoke pytest" in record["instrumentation_error"] for record in records)


def test_main_records_failed_lane_and_finishes_sample(tmp_path: Path) -> None:
    output = tmp_path / "timings.ndjson"
    status = verify_benchmark.main(
        ["--runs", "3", "--output", str(output), "--", "/usr/bin/false"]
    )
    records = [json.loads(line) for line in output.read_text().splitlines()]
    assert status == 1
    assert len(records) == 3
    assert all(record["exit_status"] == 1 for record in records)
