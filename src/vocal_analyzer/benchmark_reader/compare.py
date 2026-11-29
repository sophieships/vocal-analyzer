"""Compare saved benchmark results against a blessed baseline."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from vocal_analyzer.benchmark_reader.baselines import (
    assert_matching_corridor,
    baseline_dir,
    read_json,
    suite_from_run_dir,
)
from vocal_analyzer.benchmark_reader.findings import (
    comparator_delta_findings,
    expected_value_findings,
    expected_warning_findings,
    is_stress_reference,
    reference_pitch_findings,
)
from vocal_analyzer.benchmark_reader.metric_lookup import get_metric, has_metric
from vocal_analyzer.benchmark_reader.models import (
    BenchmarkFailureRow,
    BenchmarkResultRow,
    ComparisonFinding,
    ComparisonResult,
    ComparisonSummary,
    classification_flip_finding,
    comparator_skipped_finding,
    metric_delta_finding,
    missing_baseline_finding,
    missing_in_run_finding,
    missing_metric_finding,
    new_classification_finding,
    run_failure_finding,
)
from vocal_analyzer.benchmark_reader.relations import relation_checks
from vocal_analyzer.benchmark_reader.tolerances import (
    BASELINE_METRIC_EXEMPTIONS,
    allowed_delta,
    comparison_tolerances,
)
from vocal_analyzer.engine.method_versions import method_version


def _anchor_flip_severity(row: BenchmarkResultRow) -> str:
    tags = set(cast(list[str], row["metadata"].get("tags", [])))
    return "fail" if "baseline" in tags or "neutral" in tags else "warn"


def compare_to_baseline(
    run_dir: Path,
    baseline_name: str,
    *,
    suite_name: str | None = None,
    subset: str = "all",
) -> ComparisonResult:
    """Compare one run bundle against a blessed baseline."""
    resolved_suite = suite_from_run_dir(run_dir, suite_name)
    baseline = baseline_dir(baseline_name, resolved_suite)
    current_rows = cast(list[BenchmarkResultRow], read_json(run_dir / "results.json"))
    run_failures_path = run_dir / "failures.json"
    run_failures = (
        cast(list[BenchmarkFailureRow], read_json(run_failures_path))
        if run_failures_path.exists()
        else []
    )
    baseline_rows = cast(list[BenchmarkResultRow], read_json(baseline / "results.json"))
    if not baseline_rows:
        raise ValueError(
            f"Baseline '{baseline_name}' has no result rows — "
            f"cannot compare against an empty baseline."
        )
    # Deliberately after the baseline read: a nonexistent or empty baseline must
    # report itself as missing rather than as "corridor-off", which is what an
    # absent metadata.json would otherwise make it look like. Still ahead of all
    # tolerance work, so a genuine cross-leg comparison costs nothing.
    assert_matching_corridor(run_dir, baseline, baseline_name)
    if not current_rows and not run_failures:
        raise ValueError(
            f"Run directory '{run_dir}' has no result rows — cannot compare an empty run."
        )

    baseline_index = {row["entry_id"]: row for row in baseline_rows}
    run_failure_index = {
        failure["entry_id"]: failure
        for failure in run_failures
        if isinstance(failure, dict) and "entry_id" in failure
    }
    failures: list[ComparisonFinding] = []
    warnings: list[ComparisonFinding] = []
    info: list[ComparisonFinding] = []
    tolerances = comparison_tolerances(resolved_suite)

    for row in current_rows:
        for finding in expected_warning_findings(row):
            failures.append(finding)

        baseline_row = baseline_index.get(row["entry_id"])
        if baseline_row is None:
            warnings.append(missing_baseline_finding(entry_id=row["entry_id"]))
            continue

        current_method = row.get("result", {}).get("analysis_method_version", "1")
        baseline_method = baseline_row.get("result", {}).get("analysis_method_version", "1")
        changed_methods = [
            metric_path
            for metric_path in tolerances
            if has_metric(baseline_row, metric_path)
            and method_version(current_method, metric_path)
            != method_version(baseline_method, metric_path)
        ]
        if changed_methods:
            warnings.append(
                comparator_skipped_finding(
                    entry_id=row["entry_id"],
                    reason="Analysis method version mismatch: " + ", ".join(changed_methods),
                    comparator="analysis_method_version",
                )
            )
        metric_findings = warnings if is_stress_reference(row) else failures
        exempt_metrics = BASELINE_METRIC_EXEMPTIONS.get(row["entry_id"], frozenset())
        for metric_path, tolerance in tolerances.items():
            if not has_metric(baseline_row, metric_path):
                continue
            if not has_metric(row, metric_path):
                metric_findings.append(
                    missing_metric_finding(
                        entry_id=row["entry_id"],
                        metric=metric_path,
                    )
                )
                continue
            if metric_path in exempt_metrics:
                continue
            expected = get_metric(baseline_row, metric_path)
            actual = get_metric(row, metric_path)
            delta = abs(actual - expected)
            allowed = allowed_delta(tolerance, expected)
            if delta > allowed:
                metric_findings.append(
                    metric_delta_finding(
                        entry_id=row["entry_id"],
                        metric=metric_path,
                        expected=expected,
                        actual=actual,
                        delta=delta,
                        allowed=allowed,
                    )
                )

        reference_failures, reference_warnings = expected_value_findings(row, tolerances)
        failures.extend(reference_failures)
        warnings.extend(reference_warnings)

        comparator_metadata = row.get("metadata", {}).get("comparator_metadata")
        for finding in comparator_delta_findings(row, comparator_metadata, tolerances):
            if finding["kind"] == "comparator_skipped":
                info.append(finding)
            else:
                warnings.append(finding)

        failures.extend(reference_pitch_findings(row))

        for metric_name, current_label in row["classifications"].items():
            baseline_label = baseline_row["classifications"].get(metric_name)
            if baseline_label is None:
                if metric_name.endswith("_per_vowel"):
                    continue
                warnings.append(
                    new_classification_finding(
                        entry_id=row["entry_id"],
                        metric=metric_name,
                        actual=current_label,
                    )
                )
                continue
            if current_label == baseline_label:
                continue
            target = failures if _anchor_flip_severity(row) == "fail" else warnings
            target.append(
                classification_flip_finding(
                    entry_id=row["entry_id"],
                    metric=metric_name,
                    expected=baseline_label,
                    actual=current_label,
                )
            )

    current_entry_ids = {row["entry_id"] for row in current_rows}
    for baseline_row in baseline_rows:
        if baseline_row["entry_id"] not in current_entry_ids:
            run_failure = run_failure_index.get(baseline_row["entry_id"])
            if run_failure is not None:
                failures.append(
                    run_failure_finding(
                        entry_id=baseline_row["entry_id"],
                        error_type=run_failure.get("error_type", "Error"),
                        error=run_failure.get("error", "<no-message>"),
                    )
                )
            else:
                finding = missing_in_run_finding(entry_id=baseline_row["entry_id"])
                if subset == "all":
                    warnings.append(finding)
                else:
                    info.append(finding)

    relation_findings = relation_checks(current_rows)
    failures.extend(finding for finding in relation_findings if finding["severity"] == "fail")
    warnings.extend(finding for finding in relation_findings if finding["severity"] == "warn")
    summary: ComparisonSummary = {
        "failure_count": len(failures),
        "warning_count": len(warnings),
    }
    if info:
        summary["info_count"] = len(info)
    result: ComparisonResult = {
        "baseline_name": baseline_name,
        "run_dir": str(run_dir),
        "total_files": len(current_rows) + len(run_failure_index),
        "failures": failures,
        "warnings": warnings,
        "passed": not failures,
        "summary": summary,
    }
    if info:
        result["info"] = info
    return result
