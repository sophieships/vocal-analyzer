"""Check individual benchmark rows against their reference evidence."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from math import isfinite
from typing import cast

from vocal_analyzer.benchmark_reader.metric_lookup import (
    flatten_numeric_metrics,
    get_metric,
    has_metric,
)
from vocal_analyzer.benchmark_reader.models import (
    BenchmarkResultRow,
    ComparisonFinding,
    comparator_delta_finding,
    comparator_skipped_finding,
    expected_warning_missing_finding,
    gold_standard_deviation_finding,
    missing_metric_finding,
    unexpected_warning_fired_finding,
)
from vocal_analyzer.benchmark_reader.tolerances import allowed_delta

logger = logging.getLogger(__name__)


def metric_evidence_payloads(row: BenchmarkResultRow) -> Iterable[Mapping[str, object]]:
    result = row.get("result")
    if not isinstance(result, Mapping):
        return ()
    evidence = result.get("metric_evidence")
    if not isinstance(evidence, Mapping):
        return ()
    return tuple(payload for payload in evidence.values() if isinstance(payload, Mapping))


def _collect_metric_evidence_reasons(row: BenchmarkResultRow) -> set[str]:
    """Return the union of reason codes across every metric_evidence entry.

    Read from ``row["result"]``, not the normalized payload:
    ``_normalized_result_payload`` strips ``metric_evidence``.
    Missing or malformed entries contribute no reasons.
    """
    reasons: set[str] = set()
    for entry in metric_evidence_payloads(row):
        raw_reasons = entry.get("reasons")
        if not isinstance(raw_reasons, list):
            continue
        reasons.update(r for r in raw_reasons if isinstance(r, str) and r)
    return reasons


def expected_warning_findings(row: BenchmarkResultRow) -> list[ComparisonFinding]:
    """Emit expected_warning_missing / unexpected_warning_fired findings.

    A row that declares a non-empty ``expected_warnings`` list opts in. The
    declared set is the full expected vocabulary for the row: any reason
    code the analyzer emits that is NOT in the expected set surfaces as
    unexpected_warning_fired, and any declared reason that was NOT emitted
    surfaces as expected_warning_missing.
    """
    expected_raw = row.get("metadata", {}).get("expected_warnings")
    if not isinstance(expected_raw, (frozenset, list, set, tuple)) or not expected_raw:
        return []
    expected = {reason for reason in expected_raw if isinstance(reason, str) and reason}
    if not expected:
        return []
    emitted = _collect_metric_evidence_reasons(row)
    findings: list[ComparisonFinding] = []
    for reason_code in sorted(expected - emitted):
        findings.append(
            expected_warning_missing_finding(
                entry_id=row["entry_id"],
                reason_code=reason_code,
            )
        )
    for reason_code in sorted(emitted - expected):
        findings.append(
            unexpected_warning_fired_finding(
                entry_id=row["entry_id"],
                reason_code=reason_code,
            )
        )
    return findings


def comparator_delta_findings(
    row: BenchmarkResultRow,
    comparator_metadata: object,
    tolerances: Mapping[str, object],
) -> list[ComparisonFinding]:
    """Emit comparator_delta findings for each mapped metric beyond tolerance.

    Expected shape is ``ComparatorResult``: ``comparator`` (str), ``status``
    (only ``"ok"`` contributes delta findings), and ``values`` (mapping of
    metric_path -> float). Non-ok status, missing status, missing/malformed
    ``comparator`` or ``values``, and otherwise malformed metadata emit
    ``comparator_skipped`` info findings and log at DEBUG.
    """
    if comparator_metadata is None:
        return []
    if not isinstance(comparator_metadata, Mapping):
        logger.debug(
            "comparator_metadata for %s is not a mapping: %r",
            row["entry_id"],
            comparator_metadata,
        )
        return [
            comparator_skipped_finding(
                entry_id=row["entry_id"],
                reason="malformed_metadata",
            )
        ]
    status = comparator_metadata.get("status")
    if status != "ok":
        comparator_name = comparator_metadata.get("comparator")
        logger.debug(
            "comparator_metadata for %s has non-ok or missing status: %r",
            row["entry_id"],
            comparator_metadata,
        )
        return [
            comparator_skipped_finding(
                entry_id=row["entry_id"],
                reason="non_ok_status" if isinstance(status, str) else "missing_status",
                comparator=comparator_name if isinstance(comparator_name, str) else None,
                status=status if isinstance(status, str) else None,
            )
        ]
    comparator_name = comparator_metadata.get("comparator")
    values = comparator_metadata.get("values")
    if not isinstance(comparator_name, str) or not isinstance(values, Mapping):
        logger.debug(
            "comparator_metadata for %s missing 'comparator' or 'values': %r",
            row["entry_id"],
            comparator_metadata,
        )
        return [
            comparator_skipped_finding(
                entry_id=row["entry_id"],
                reason="malformed_result",
                comparator=comparator_name if isinstance(comparator_name, str) else None,
            )
        ]

    findings: list[ComparisonFinding] = []
    for metric_path_raw, reported in values.items():
        if not isinstance(metric_path_raw, str):
            continue
        # Reject bools explicitly — they pass isinstance(_, int) but a True/False
        # in a numeric comparator field is almost always a misconfiguration.
        if isinstance(reported, bool):
            continue
        if not isinstance(reported, (int, float)) or not isfinite(float(reported)):
            continue
        if not has_metric(row, metric_path_raw):
            continue
        tolerance = tolerances.get(metric_path_raw)
        if tolerance is None:
            continue
        actual = get_metric(row, metric_path_raw)
        expected = float(reported)
        delta = abs(actual - expected)
        allowed = allowed_delta(tolerance, expected)
        if delta > allowed:
            findings.append(
                comparator_delta_finding(
                    entry_id=row["entry_id"],
                    metric=metric_path_raw,
                    comparator=comparator_name,
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    allowed=allowed,
                )
            )
    return findings


def reference_pitch_findings(row: BenchmarkResultRow) -> list[ComparisonFinding]:
    """Emit failures when PTDB-TUG frame-level pitch metrics exceed thresholds."""
    metadata = row.get("metadata", {})
    reference_source = metadata.get("reference_source")
    if not isinstance(reference_source, Mapping):
        return []
    thresholds = reference_source.get("frame_metric_thresholds")
    if not isinstance(thresholds, Mapping):
        return []
    result = row.get("result")
    if not isinstance(result, Mapping):
        return []
    pitch_reference = result.get("pitch_reference")
    if not isinstance(pitch_reference, Mapping):
        return [
            missing_metric_finding(
                entry_id=row["entry_id"],
                metric="pitch_reference",
            )
        ]
    metrics = pitch_reference.get("metrics")
    if not isinstance(metrics, Mapping):
        return [
            missing_metric_finding(
                entry_id=row["entry_id"],
                metric="pitch_reference.metrics",
            )
        ]

    findings: list[ComparisonFinding] = []
    for metric_name, threshold_payload in thresholds.items():
        if not isinstance(metric_name, str) or not isinstance(threshold_payload, Mapping):
            continue
        raw_value = metrics.get(metric_name)
        if not isinstance(raw_value, (int, float)) or not isfinite(float(raw_value)):
            findings.append(
                missing_metric_finding(
                    entry_id=row["entry_id"],
                    metric=f"pitch_reference.{metric_name}",
                )
            )
            continue
        value = float(raw_value)
        minimum = threshold_payload.get("min")
        if isinstance(minimum, (int, float)) and value < float(minimum):
            findings.append(
                gold_standard_deviation_finding(
                    entry_id=row["entry_id"],
                    metric=f"pitch_reference.{metric_name}",
                    expected=float(minimum),
                    actual=value,
                    delta=float(minimum) - value,
                    allowed=0.0,
                )
            )
        maximum = threshold_payload.get("max")
        if isinstance(maximum, (int, float)) and value > float(maximum):
            findings.append(
                gold_standard_deviation_finding(
                    entry_id=row["entry_id"],
                    metric=f"pitch_reference.{metric_name}",
                    expected=float(maximum),
                    actual=value,
                    delta=value - float(maximum),
                    allowed=0.0,
                )
            )
    return findings


def is_stress_reference(row: BenchmarkResultRow) -> bool:
    """Identify anchor rows whose metric deviations are warnings."""
    return row.get("dataset") == "klattwerk_anchors" and "stress" in cast(
        list[str], row["metadata"].get("tags", [])
    )


def expected_value_findings(
    row: BenchmarkResultRow, tolerances: Mapping[str, object]
) -> tuple[list[ComparisonFinding], list[ComparisonFinding]]:
    """Compare exact references without requiring a blessed continuity baseline."""
    findings: list[ComparisonFinding] = []
    expected_values = row.get("metadata", {}).get("expected_values")
    for metric_path, expected in flatten_numeric_metrics(expected_values).items():
        if row.get("dataset") == "klattwerk_anchors" and metric_path == "formants.f4_median":
            continue
        if not has_metric(row, metric_path):
            findings.append(
                missing_metric_finding(
                    entry_id=row["entry_id"],
                    metric=metric_path,
                )
            )
            continue
        tolerance = tolerances.get(metric_path)
        if tolerance is None:
            continue
        actual = get_metric(row, metric_path)
        delta = abs(actual - expected)
        allowed = allowed_delta(tolerance, expected)
        if delta > allowed:
            findings.append(
                gold_standard_deviation_finding(
                    entry_id=row["entry_id"],
                    metric=metric_path,
                    expected=expected,
                    actual=actual,
                    delta=delta,
                    allowed=allowed,
                )
            )
    return ([], findings) if is_stress_reference(row) else (findings, [])
