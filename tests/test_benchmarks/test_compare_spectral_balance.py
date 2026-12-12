"""Comparisons of spectral balance and recording levels."""

from __future__ import annotations

from pathlib import Path

import pytest

from benchmarks import compare
from tests.helpers.benchmark_rows import benchmark_row, write_json
from vocal_analyzer.benchmark_reader import baselines
from vocal_analyzer.benchmark_reader.baselines import baseline_dir
from vocal_analyzer.benchmark_reader.compare import compare_to_baseline


def test_exact_comparison_ignores_frame_level_capture_estimates() -> None:
    first = benchmark_row("entry-1")
    second = benchmark_row("entry-1")
    second["result"]["audio_info"].update(
        estimated_snr_db=32.0, noise_floor_dbfs=-54.0, spl_stability_db=6.5
    )
    assert compare.compare_exact_rows([first], [second]) == []


@pytest.mark.parametrize(
    ("field", "expected", "inside", "outside", "delta", "allowed"),
    [
        # 0.1 x 20 dB = 2.0 dB exceeds the 1.0 dB floor.
        ("alpha_ratio_db", -20.0, -21.5, -22.5, 2.5, 2.0),
        # 0.1 x 5 dB = 0.5 dB, so the 1.0 dB floor applies.
        ("hammarberg_index_db", 5.0, 5.8, 6.5, 1.5, 1.0),
        # 0.1 x 8 dB/oct = 0.8, so the 2.0 dB/oct floor applies.
        ("spectral_slope_db_per_oct", -8.0, -9.5, -10.5, 2.5, 2.0),
    ],
)
def test_compare_to_baseline_checks_spectral_balance_metrics(
    tmp_path: Path,
    monkeypatch,
    field: str,
    expected: float,
    inside: float,
    outside: float,
    delta: float,
    allowed: float,
) -> None:
    monkeypatch.setattr(baselines, "baseline_root", lambda _suite_name: tmp_path / "baselines")
    baseline = baseline_dir("public-seed-v1")
    baseline.mkdir(parents=True)

    def row(entry_id: str, value: float) -> dict[str, object]:
        payload = benchmark_row(entry_id)
        payload["result"]["voice_quality"][field] = value
        return payload

    write_json(
        baseline / "results.json",
        [
            compare._normalized_result_payload(row("entry-1", expected)),
            compare._normalized_result_payload(row("entry-2", expected)),
        ],
    )

    write_json(
        tmp_path / "inside" / "results.json", [row("entry-1", expected), row("entry-2", inside)]
    )
    within = compare_to_baseline(tmp_path / "inside", "public-seed-v1")
    assert within["passed"] is True
    assert within["failures"] == []

    write_json(
        tmp_path / "outside" / "results.json", [row("entry-1", expected), row("entry-2", outside)]
    )
    beyond = compare_to_baseline(tmp_path / "outside", "public-seed-v1")
    assert beyond["passed"] is False
    assert beyond["failures"] == [
        {
            "entry_id": "entry-2",
            "kind": "metric_delta",
            "metric": f"voice_quality.{field}",
            "expected": expected,
            "actual": outside,
            "delta": pytest.approx(delta),
            "allowed": allowed,
        }
    ]
