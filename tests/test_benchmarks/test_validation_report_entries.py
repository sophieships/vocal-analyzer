"""What a validation report says about individual entries: their caveats and expected metrics."""

from __future__ import annotations

from pathlib import Path

from benchmarks import validation_report
from tests.helpers.benchmark_rows import write_json


def _run_dir(tmp_path: Path, rows: list[dict[str, object]]) -> Path:
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    write_json(run_dir / "metadata.json", {"suite": "gold-standard"})
    write_json(run_dir / "results.json", rows)
    return run_dir


def test_report_lists_each_entry_validation_boundary(tmp_path: Path) -> None:
    run_dir = _run_dir(
        tmp_path,
        [
            {
                "entry_id": "entry-egg",
                "metadata": {"reference_source": {"validation_boundary": "EGG-derived F0 only"}},
                "result": {},
            },
            {"entry_id": "entry-plain", "metadata": {}, "result": {}},
        ],
    )

    report = validation_report.build_validation_report(run_dir)

    assert report["entry_validation_boundaries"] == [
        {"entry_id": "entry-egg", "boundary": "EGG-derived F0 only"}
    ]
    markdown = validation_report.render_markdown(report)
    assert "## Entry Boundaries\n\n- `entry-egg`: EGG-derived F0 only\n" in markdown


def test_report_lists_the_tier_of_an_expected_metric_no_result_measured(
    tmp_path: Path,
) -> None:
    run_dir = _run_dir(
        tmp_path,
        [
            {
                "entry_id": "entry-1",
                "metadata": {
                    "expected_values": {"formants": {"whole_recording": {"f2_median": 1500.0}}}
                },
                "result": {"formants": {"whole_recording": {"f2_median": None}}},
            }
        ],
    )

    report = validation_report.build_validation_report(run_dir)

    assert report["evidence_tiers"]["formants.whole_recording.f2_median"] == "externally anchored"
    markdown = validation_report.render_markdown(report)
    assert "- `formants.whole_recording.f2_median`: externally anchored\n" in markdown
