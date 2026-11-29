"""The pvqd-pilot comparison checks PVQD perception predictions against the baseline."""

from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks import compare
from tests.helpers.benchmark_rows import benchmark_row, write_json
from vocal_analyzer.benchmark_reader import baselines
from vocal_analyzer.benchmark_reader.baselines import baseline_dir
from vocal_analyzer.benchmark_reader.compare import compare_to_baseline
from vocal_analyzer.benchmark_reader.models import BenchmarkResultRow


def _with_severity(row: BenchmarkResultRow, severity: float) -> BenchmarkResultRow:
    row["result"]["voice_quality_perception"] = {
        "severity": severity,
        "roughness": 20.0,
        "breathiness": 20.0,
        "strain": 20.0,
    }
    return row


@pytest.mark.parametrize(
    ("run_severity", "expected_failures"),
    [
        pytest.param(34.0, [], id="within-5-points"),
        pytest.param(
            36.0,
            [("pvqd-bl01-enss", "voice_quality_perception.severity")],
            id="beyond-5-points",
        ),
    ],
)
def test_pvqd_comparison_checks_perception_predictions(
    tmp_path: Path,
    monkeypatch,
    run_severity: float,
    expected_failures: list[tuple[str, str]],
) -> None:
    monkeypatch.setattr(baselines, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = baseline_dir("pvqd-v1", "pvqd-pilot")
    baseline.mkdir(parents=True)
    write_json(
        baseline / "results.json",
        [compare._normalized_result_payload(_with_severity(benchmark_row("pvqd-bl01-enss"), 30.0))],
    )
    write_json(
        tmp_path / "run" / "results.json",
        [_with_severity(benchmark_row("pvqd-bl01-enss"), run_severity)],
    )

    result = compare_to_baseline(tmp_path / "run", "pvqd-v1", suite_name="pvqd-pilot")

    assert [(f["entry_id"], f["metric"]) for f in result["failures"]] == expected_failures
