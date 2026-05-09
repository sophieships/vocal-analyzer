"""Render reviewable validation reports from benchmark artifacts."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from math import isfinite, sqrt
from pathlib import Path
from statistics import median, stdev
from typing import Any, cast

from benchmarks.models import BenchmarkResultRow, ComparisonFinding, ComparisonResult
from benchmarks.reporting import write_json
from benchmarks.suites import get_suite_manifest, suite_choices, suite_lane
from benchmarks.tolerances import METRIC_TOLERANCES

VALIDATION_BOUNDARY = (
    "Acoustic benchmark evidence only. These reports do not claim perceptual, "
    "listener, gender-classification, pathology, diagnostic, clinical, or "
    "outcome validation."
)
LIMITS_OF_AGREEMENT_MIN_N = 10
VOICE_QUALITY_METRIC_PATHS: tuple[str, ...] = (
    "voice_quality.cpps_db",
    "harmonicity.mean_hnr_db",
    "voice_quality.residual_h1_db",
    "voice_quality.corrected_h1_h2_db",
    "voice_quality.raw_h1_h2_db",
    "voice_quality.h1_a3_db",
    "voice_quality.alpha_ratio_db",
    "voice_quality.hammarberg_index_db",
    "voice_quality.spectral_slope_db_per_oct",
    "voice_quality.jitter_local_percent",
    "voice_quality.shimmer_local_percent",
)

NON_CLAIMS: tuple[str, ...] = (
    "No perceptual-correlation or listener-outcome prediction claim.",
    "No gender-classification claim.",
    "No transfeminine outcome-validation claim.",
    "No pathology, clinical diagnosis, screening, or treatment guidance claim.",
    "No speaker-verification or identity-validation claim.",
    "No accent, dialect, language, device, or population robustness claim beyond the tested rows.",
)

VALIDATION_SCOPE: dict[str, object] = {
    "externally_anchored": (
        "Selected acoustic pitch, formant, and synthetic voice-quality checks "
        "compare analyzer output with explicit acoustic references or generated fixtures."
    ),
    "continuity_tested": (
        "Blessed benchmark suites check that descriptive acoustic outputs and "
        "recording-condition warnings remain stable within documented tolerances."
    ),
    "descriptive_only": (
        "Metrics describe acoustic properties in the analyzed recording; they are "
        "not validated perceptual, demographic, clinical, or outcome predictors."
    ),
    "experimental": (
        "Speaker similarity is a user-enrolled acoustic cue and is not speaker verification."
    ),
    "not_validated": NON_CLAIMS,
}

EvidenceTier = str


def _read_json(path: Path, default: object) -> object:
    if not path.exists():
        return default
    return json.loads(path.read_text())


def _flatten_expected_values(payload: object, prefix: str = "") -> dict[str, float]:
    if not isinstance(payload, Mapping):
        return {}
    flattened: dict[str, float] = {}
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            flattened.update(_flatten_expected_values(value, path))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            flattened[path] = float(value)
    return flattened


def _finding_metric(finding: Mapping[str, object]) -> str | None:
    metric = finding.get("metric")
    return metric if isinstance(metric, str) and metric else None


def _expected_metric_paths(rows: Sequence[BenchmarkResultRow]) -> set[str]:
    paths: set[str] = set()
    for row in rows:
        metadata = row.get("metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        paths.update(_flatten_expected_values(metadata.get("expected_values")))
    return paths


def _all_result_metric_paths(rows: Sequence[BenchmarkResultRow]) -> set[str]:
    paths: set[str] = set()
    for row in rows:
        result = row.get("result", {})
        if not isinstance(result, Mapping):
            continue
        paths.update(_flatten_numeric_paths(result))
    return paths


def _flatten_numeric_paths(payload: object, prefix: str = "") -> set[str]:
    if not isinstance(payload, Mapping):
        return set()
    paths: set[str] = set()
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            paths.update(_flatten_numeric_paths(value, path))
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            paths.add(path)
    return paths


def _evidence_tiers(rows: Sequence[BenchmarkResultRow]) -> dict[str, EvidenceTier]:
    expected_paths = _expected_metric_paths(rows)
    result_paths = _all_result_metric_paths(rows)
    tiered: dict[str, EvidenceTier] = {}
    for metric in sorted(result_paths | set(METRIC_TOLERANCES) | expected_paths):
        expected_alias = _expected_metric_alias(metric)
        if metric in expected_paths or expected_alias in expected_paths:
            tiered[metric] = "externally anchored"
        elif metric in METRIC_TOLERANCES:
            tiered[metric] = "continuity-tested"
        elif metric.startswith("speaker_similarity"):
            tiered[metric] = "experimental"
        else:
            tiered[metric] = "descriptive only"
    return tiered


def _expected_metric_alias(metric: str) -> str:
    if metric.startswith("formants.whole_recording."):
        return metric.replace("formants.whole_recording.", "formants.", 1)
    return metric


def _corpus_provenance(suite_name: str) -> list[dict[str, object]]:
    manifest = get_suite_manifest(suite_name)
    rows: list[dict[str, object]] = []
    for key, archive in sorted(manifest.archives.items()):
        rows.append(
            {
                "archive_key": key,
                "url": archive.url,
                "format": archive.format,
                "license_spdx": archive.license_spdx,
                "commercial_use": archive.commercial_use,
                "redistribution": archive.redistribution,
                "note": archive.note,
            }
        )
    return rows


def _row_boundaries(rows: Sequence[BenchmarkResultRow]) -> list[dict[str, str]]:
    boundaries: list[dict[str, str]] = []
    for row in rows:
        metadata = row.get("metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        reference_source = metadata.get("reference_source")
        if not isinstance(reference_source, Mapping):
            continue
        boundary = reference_source.get("validation_boundary")
        if isinstance(boundary, str) and boundary:
            boundaries.append({"entry_id": row["entry_id"], "boundary": boundary})
    return boundaries


def _findings_by_kind(
    findings: Sequence[ComparisonFinding],
    kind: str,
) -> list[ComparisonFinding]:
    return [finding for finding in findings if finding.get("kind") == kind]


def _pitch_reference_aggregate(
    rows: Sequence[BenchmarkResultRow],
) -> dict[str, dict[str, float | int]]:
    values_by_metric: dict[str, list[float]] = {}
    for row in rows:
        result = row.get("result")
        if not isinstance(result, Mapping):
            continue
        pitch_reference = result.get("pitch_reference")
        if not isinstance(pitch_reference, Mapping):
            continue
        metrics = pitch_reference.get("metrics")
        if not isinstance(metrics, Mapping):
            continue
        for metric_name, value in metrics.items():
            if isinstance(metric_name, str) and isinstance(value, (int, float)):
                values_by_metric.setdefault(metric_name, []).append(float(value))
    return {
        metric_name: {
            "n": len(values),
            "mean": round(sum(values) / len(values), 6),
            "max": round(max(values), 6),
        }
        for metric_name, values in sorted(values_by_metric.items())
        if values
    }


def _numeric_metric(row: BenchmarkResultRow, path: str) -> float | None:
    value: object = row.get("result")
    for part in path.split("."):
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    return None


def _comparison_tolerances(suite_name: str) -> Mapping[str, object]:
    manifest = get_suite_manifest(suite_name)
    return METRIC_TOLERANCES | dict(manifest.metric_tolerances)


def _allowed_delta(tolerance: object, expected: float) -> float:
    allowed_delta = getattr(tolerance, "allowed_delta", None)
    if not callable(allowed_delta):
        raise ValueError(f"Invalid metric tolerance for expected value {expected!r}")
    return float(allowed_delta(expected))


def _expected_value_aggregate(
    rows: Sequence[BenchmarkResultRow],
    suite_name: str,
) -> dict[str, object]:
    tolerances = _comparison_tolerances(suite_name)
    by_metric: dict[str, dict[str, object]] = {}
    expected_row_count = 0
    for row in rows:
        metadata = row.get("metadata", {})
        if not isinstance(metadata, Mapping):
            continue
        expected_values = _flatten_expected_values(metadata.get("expected_values"))
        if expected_values:
            expected_row_count += 1
        for metric_path, expected in expected_values.items():
            metric = by_metric.setdefault(
                metric_path,
                {
                    "expected_count": 0,
                    "measured_count": 0,
                    "missing_count": 0,
                    "pass_count": 0,
                    "fail_count": 0,
                    "unchecked_count": 0,
                    "differences": [],
                    "absolute_errors": [],
                },
            )
            metric["expected_count"] = int(metric["expected_count"]) + 1
            actual = _numeric_metric(row, metric_path)
            if actual is None:
                metric["missing_count"] = int(metric["missing_count"]) + 1
                continue
            metric["measured_count"] = int(metric["measured_count"]) + 1
            difference = actual - expected
            absolute_error = abs(difference)
            cast(list[float], metric["differences"]).append(difference)
            cast(list[float], metric["absolute_errors"]).append(absolute_error)
            tolerance = tolerances.get(metric_path)
            if tolerance is None:
                metric["unchecked_count"] = int(metric["unchecked_count"]) + 1
                continue
            allowed = _allowed_delta(tolerance, expected)
            if absolute_error <= allowed:
                metric["pass_count"] = int(metric["pass_count"]) + 1
            else:
                metric["fail_count"] = int(metric["fail_count"]) + 1

    rendered: dict[str, dict[str, object]] = {}
    for metric_path, payload in sorted(by_metric.items()):
        differences = cast(list[float], payload.pop("differences"))
        absolute_errors = cast(list[float], payload.pop("absolute_errors"))
        expected_count = int(payload["expected_count"])
        missing_count = int(payload["missing_count"])
        metric_payload: dict[str, object] = {
            **payload,
            "missing_rate": round(missing_count / expected_count, 6)
            if expected_count
            else 0.0,
        }
        if differences:
            mean_difference = sum(differences) / len(differences)
            metric_payload.update(
                {
                    "bias": round(mean_difference, 6),
                    "mae": round(sum(absolute_errors) / len(absolute_errors), 6),
                    "median_absolute_error": round(median(absolute_errors), 6),
                    "rmse": round(
                        sqrt(sum(value * value for value in differences) / len(differences)),
                        6,
                    ),
                    "max_abs_error": round(max(absolute_errors), 6),
                }
            )
            if len(differences) >= LIMITS_OF_AGREEMENT_MIN_N:
                sd_difference = stdev(differences)
                metric_payload["limits_of_agreement"] = {
                    "method": "mean_difference_plus_minus_1.96_sd",
                    "lower": round(mean_difference - 1.96 * sd_difference, 6),
                    "upper": round(mean_difference + 1.96 * sd_difference, 6),
                    "n": len(differences),
                    "note": "Descriptive agreement summary for benchmark rows only.",
                }
            else:
                metric_payload["limits_of_agreement"] = {
                    "status": "insufficient_n",
                    "minimum_n": LIMITS_OF_AGREEMENT_MIN_N,
                }
        rendered[metric_path] = metric_payload

    return {
        "row_count": expected_row_count,
        "metric_count": len(rendered),
        "metrics": rendered,
        "note": (
            "Aggregate agreement statistics summarize expected-value benchmark rows only; "
            "they are not population accuracy, perception, or clinical validation."
        ),
    }


def _voice_quality_aggregate(
    rows: Sequence[BenchmarkResultRow],
) -> dict[str, object]:
    voice_rows = [
        row
        for row in rows
        if "voice_quality_anchor" in set(row.get("metadata", {}).get("tags", []))
    ]
    if not voice_rows:
        return {}

    metrics: dict[str, dict[str, float | int]] = {}
    evidence_tiers = _evidence_tiers(rows)
    for path in VOICE_QUALITY_METRIC_PATHS:
        values = [
            value
            for row in voice_rows
            if (value := _numeric_metric(row, path)) is not None
        ]
        missing_count = len(voice_rows) - len(values)
        payload: dict[str, float | int | str] = {
            "n": len(values),
            "missing_count": missing_count,
            "missing_rate": round(missing_count / len(voice_rows), 6),
            "evidence_tier": evidence_tiers.get(path, "descriptive only"),
        }
        if values:
            payload.update(
                {
                    "mean": round(sum(values) / len(values), 6),
                    "min": round(min(values), 6),
                    "max": round(max(values), 6),
                }
            )
        metrics[path] = payload

    confidence_counts: dict[str, int] = {}
    warning_counts: dict[str, int] = {}
    for row in voice_rows:
        result = row.get("result")
        if not isinstance(result, Mapping):
            continue
        evidence = result.get("metric_evidence")
        if isinstance(evidence, Mapping):
            voice_quality = evidence.get("voice_quality")
            if isinstance(voice_quality, Mapping):
                confidence = voice_quality.get("confidence")
                if isinstance(confidence, str) and confidence:
                    confidence_counts[confidence] = confidence_counts.get(confidence, 0) + 1
                reasons = voice_quality.get("reasons")
                if isinstance(reasons, list):
                    for reason in reasons:
                        if isinstance(reason, str) and reason:
                            warning_counts[reason] = warning_counts.get(reason, 0) + 1
        warnings = result.get("measurement_warnings")
        if isinstance(warnings, list):
            for warning in warnings:
                if isinstance(warning, str) and warning:
                    warning_counts[warning] = warning_counts.get(warning, 0) + 1

    return {
        "row_count": len(voice_rows),
        "metrics": metrics,
        "comparator_agreement": _voice_quality_comparator_agreement(voice_rows),
        "confidence_counts": dict(sorted(confidence_counts.items())),
        "warning_counts": dict(sorted(warning_counts.items())),
    }


def _voice_quality_comparator_agreement(
    rows: Sequence[BenchmarkResultRow],
) -> dict[str, object]:
    tolerances = _comparison_tolerances("gold-standard")
    by_comparator: dict[str, dict[str, object]] = {}
    for row in rows:
        metadata = row.get("metadata", {})
        comparator_metadata = (
            metadata.get("comparator_metadata") if isinstance(metadata, Mapping) else None
        )
        if comparator_metadata is None:
            continue
        if not isinstance(comparator_metadata, Mapping):
            comparator_payload = by_comparator.setdefault(
                "<malformed>",
                {
                    "row_count": 0,
                    "status_counts": Counter(),
                    "issue_counts": Counter(),
                    "metrics": {},
                },
            )
            comparator_payload["row_count"] = int(comparator_payload["row_count"]) + 1
            cast(Counter[str], comparator_payload["status_counts"])["malformed"] += 1
            cast(Counter[str], comparator_payload["issue_counts"])["malformed_metadata"] += 1
            continue
        comparator_name = comparator_metadata.get("comparator")
        comparator = comparator_name if isinstance(comparator_name, str) else "<unknown>"
        comparator_payload = by_comparator.setdefault(
            comparator,
            {
                "row_count": 0,
                "status_counts": Counter(),
                "issue_counts": Counter(),
                "metrics": {},
            },
        )
        comparator_payload["row_count"] = int(comparator_payload["row_count"]) + 1
        status = comparator_metadata.get("status")
        status_key = status if isinstance(status, str) and status else "missing_status"
        cast(Counter[str], comparator_payload["status_counts"])[status_key] += 1
        values = comparator_metadata.get("values")
        issue_counts = cast(Counter[str], comparator_payload["issue_counts"])
        if not isinstance(comparator_name, str):
            issue_counts["missing_comparator"] += 1
        if status != "ok":
            issue_counts["non_ok_status"] += 1
            continue
        if not isinstance(values, Mapping):
            issue_counts["malformed_values"] += 1
            continue
        metrics = cast(dict[str, dict[str, object]], comparator_payload["metrics"])
        for metric_path, comparator_value in values.items():
            if not isinstance(metric_path, str):
                issue_counts["non_string_metric_path"] += 1
                continue
            if isinstance(comparator_value, bool):
                issue_counts["bool_value"] += 1
                continue
            if not isinstance(comparator_value, (int, float)):
                issue_counts["non_numeric_value"] += 1
                continue
            if not isfinite(float(comparator_value)):
                issue_counts["non_finite_value"] += 1
                continue
            metric_payload = metrics.setdefault(
                metric_path,
                {
                    "expected_count": 0,
                    "measured_count": 0,
                    "missing_count": 0,
                    "pass_count": 0,
                    "fail_count": 0,
                    "unchecked_count": 0,
                    "differences": [],
                    "absolute_errors": [],
                },
            )
            metric_payload["expected_count"] = int(metric_payload["expected_count"]) + 1
            actual = _numeric_metric(row, metric_path)
            if actual is None:
                metric_payload["missing_count"] = int(metric_payload["missing_count"]) + 1
                continue
            expected = float(comparator_value)
            difference = actual - expected
            absolute_error = abs(difference)
            metric_payload["measured_count"] = int(metric_payload["measured_count"]) + 1
            cast(list[float], metric_payload["differences"]).append(difference)
            cast(list[float], metric_payload["absolute_errors"]).append(absolute_error)
            tolerance = tolerances.get(metric_path)
            if tolerance is None:
                metric_payload["unchecked_count"] = int(metric_payload["unchecked_count"]) + 1
                continue
            if absolute_error <= _allowed_delta(tolerance, expected):
                metric_payload["pass_count"] = int(metric_payload["pass_count"]) + 1
            else:
                metric_payload["fail_count"] = int(metric_payload["fail_count"]) + 1

    rendered: dict[str, object] = {}
    for comparator, payload in sorted(by_comparator.items()):
        metrics = cast(dict[str, dict[str, object]], payload["metrics"])
        rendered_metrics: dict[str, dict[str, object]] = {}
        for metric_path, metric_payload in sorted(metrics.items()):
            differences = cast(list[float], metric_payload.pop("differences"))
            absolute_errors = cast(list[float], metric_payload.pop("absolute_errors"))
            expected_count = int(metric_payload["expected_count"])
            missing_count = int(metric_payload["missing_count"])
            rendered_metric: dict[str, object] = {
                **metric_payload,
                "missing_rate": round(missing_count / expected_count, 6)
                if expected_count
                else 0.0,
            }
            if differences:
                rendered_metric.update(
                    {
                        "bias": round(sum(differences) / len(differences), 6),
                        "mae": round(sum(absolute_errors) / len(absolute_errors), 6),
                        "rmse": round(
                            sqrt(
                                sum(value * value for value in differences)
                                / len(differences)
                            ),
                            6,
                        ),
                        "max_abs_error": round(max(absolute_errors), 6),
                    }
                )
            rendered_metrics[metric_path] = rendered_metric
        rendered[comparator] = {
            "row_count": payload["row_count"],
            "status_counts": dict(sorted(cast(Counter[str], payload["status_counts"]).items())),
            "issue_counts": dict(sorted(cast(Counter[str], payload["issue_counts"]).items())),
            "metrics": rendered_metrics,
            "note": (
                "Comparator agreement summarizes offline acoustic references for "
                "benchmark rows only; it is not perceptual, diagnostic, pathology, "
                "clinical, or outcome validation."
            ),
        }
    return rendered


def _metric_evidence_reasons(row: BenchmarkResultRow) -> set[str]:
    result = row.get("result")
    if not isinstance(result, Mapping):
        return set()
    evidence = result.get("metric_evidence")
    if not isinstance(evidence, Mapping):
        return set()
    reasons: set[str] = set()
    for payload in evidence.values():
        if not isinstance(payload, Mapping):
            continue
        raw_reasons = payload.get("reasons")
        if isinstance(raw_reasons, list):
            reasons.update(reason for reason in raw_reasons if isinstance(reason, str))
    return reasons


def _metric_evidence_payloads(row: BenchmarkResultRow) -> Iterable[Mapping[str, object]]:
    result = row.get("result")
    if not isinstance(result, Mapping):
        return ()
    evidence = result.get("metric_evidence")
    if not isinstance(evidence, Mapping):
        return ()
    return tuple(payload for payload in evidence.values() if isinstance(payload, Mapping))


def _warning_expectation_summary(
    rows: Sequence[BenchmarkResultRow],
) -> dict[str, object]:
    checked_rows = []
    reason_counts: dict[str, int] = {}
    missing_total = 0
    unexpected_total = 0
    for row in rows:
        metadata = row.get("metadata", {})
        expected_raw = metadata.get("expected_warnings") if isinstance(metadata, Mapping) else None
        if not isinstance(expected_raw, (list, tuple, set, frozenset)) or not expected_raw:
            continue
        expected = {reason for reason in expected_raw if isinstance(reason, str)}
        emitted = _metric_evidence_reasons(row)
        missing = sorted(expected - emitted)
        unexpected = sorted(emitted - expected)
        for reason in expected:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
        missing_total += len(missing)
        unexpected_total += len(unexpected)
        checked_rows.append(
            {
                "entry_id": row["entry_id"],
                "expected_count": len(expected),
                "emitted_count": len(emitted),
                "missing": missing,
                "unexpected": unexpected,
            }
        )

    if not checked_rows:
        return {}
    return {
        "checked_rows": len(checked_rows),
        "passing_rows": sum(
            1 for row in checked_rows if not row["missing"] and not row["unexpected"]
        ),
        "missing_reason_count": missing_total,
        "unexpected_reason_count": unexpected_total,
        "expected_reason_counts": dict(sorted(reason_counts.items())),
        "rows": checked_rows,
    }


def _stressor_rows(rows: Sequence[BenchmarkResultRow]) -> list[BenchmarkResultRow]:
    return [
        row
        for row in rows
        if isinstance(row.get("metadata"), Mapping)
        and isinstance(row["metadata"].get("stressor_family"), str)
        and isinstance(row["metadata"].get("stressor_severity"), str)
    ]


def _warning_contract_for_rows(rows: Sequence[BenchmarkResultRow]) -> dict[str, object]:
    expected_count = 0
    emitted_count = 0
    true_positive_count = 0
    missing_count = 0
    unexpected_count = 0
    expected_reason_counts: Counter[str] = Counter()
    emitted_reason_counts: Counter[str] = Counter()
    checked_rows = 0
    passing_rows = 0
    for row in rows:
        metadata = row.get("metadata", {})
        expected_raw = metadata.get("expected_warnings") if isinstance(metadata, Mapping) else None
        if not isinstance(expected_raw, (list, tuple, set, frozenset)) or not expected_raw:
            continue
        checked_rows += 1
        expected = {reason for reason in expected_raw if isinstance(reason, str)}
        emitted = _metric_evidence_reasons(row)
        true_positive = expected & emitted
        missing = expected - emitted
        unexpected = emitted - expected
        expected_count += len(expected)
        emitted_count += len(emitted)
        true_positive_count += len(true_positive)
        missing_count += len(missing)
        unexpected_count += len(unexpected)
        expected_reason_counts.update(expected)
        emitted_reason_counts.update(emitted)
        if not missing and not unexpected:
            passing_rows += 1

    payload: dict[str, object] = {
        "checked_rows": checked_rows,
        "passing_rows": passing_rows,
        "expected_reason_count": expected_count,
        "emitted_reason_count": emitted_count,
        "true_positive_reason_count": true_positive_count,
        "missing_reason_count": missing_count,
        "unexpected_reason_count": unexpected_count,
        "expected_reason_counts": dict(sorted(expected_reason_counts.items())),
        "emitted_reason_counts": dict(sorted(emitted_reason_counts.items())),
    }
    if expected_count:
        payload["recall"] = round(true_positive_count / expected_count, 6)
    if emitted_count:
        payload["precision"] = round(true_positive_count / emitted_count, 6)
    return payload


def _metric_missing_rates_for_rows(rows: Sequence[BenchmarkResultRow]) -> dict[str, object]:
    metric_paths = tuple(sorted(METRIC_TOLERANCES))
    metric_payloads: dict[str, dict[str, int | float]] = {}
    total_checks = 0
    total_missing = 0
    for metric_path in metric_paths:
        missing_count = sum(1 for row in rows if _numeric_metric(row, metric_path) is None)
        checked_count = len(rows)
        total_checks += checked_count
        total_missing += missing_count
        metric_payloads[metric_path] = {
            "checked_count": checked_count,
            "missing_count": missing_count,
            "missing_rate": round(missing_count / checked_count, 6)
            if checked_count
            else 0.0,
        }
    return {
        "overall": {
            "checked_count": total_checks,
            "missing_count": total_missing,
            "missing_rate": round(total_missing / total_checks, 6)
            if total_checks
            else 0.0,
        },
        "metrics": metric_payloads,
    }


def _confidence_downgrade_for_rows(rows: Sequence[BenchmarkResultRow]) -> dict[str, object]:
    confidence_counts: Counter[str] = Counter()
    reason_counts: Counter[str] = Counter()
    evidence_count = 0
    downgraded_count = 0
    for row in rows:
        for evidence in _metric_evidence_payloads(row):
            confidence = evidence.get("confidence")
            if isinstance(confidence, str) and confidence:
                evidence_count += 1
                confidence_counts[confidence] += 1
                if confidence != "high":
                    downgraded_count += 1
            reasons = evidence.get("reasons")
            if isinstance(reasons, list):
                reason_counts.update(reason for reason in reasons if isinstance(reason, str))
    return {
        "evidence_count": evidence_count,
        "downgraded_count": downgraded_count,
        "downgrade_rate": round(downgraded_count / evidence_count, 6)
        if evidence_count
        else 0.0,
        "confidence_counts": dict(sorted(confidence_counts.items())),
        "reason_counts": dict(sorted(reason_counts.items())),
    }


def _drift_vs_clean_for_rows(
    rows: Sequence[BenchmarkResultRow],
    clean_by_entry_id: Mapping[str, BenchmarkResultRow],
) -> dict[str, object]:
    metric_differences: dict[str, list[float]] = defaultdict(list)
    matched_rows = 0
    for row in rows:
        metadata = row.get("metadata", {})
        base_entry_id = metadata.get("base_entry_id") if isinstance(metadata, Mapping) else None
        if not isinstance(base_entry_id, str):
            continue
        clean = clean_by_entry_id.get(base_entry_id)
        if clean is None:
            continue
        matched_rows += 1
        for metric_path in sorted(METRIC_TOLERANCES):
            control_value = _numeric_metric(row, metric_path)
            clean_value = _numeric_metric(clean, metric_path)
            if control_value is None or clean_value is None:
                continue
            metric_differences[metric_path].append(control_value - clean_value)

    metrics: dict[str, dict[str, float | int]] = {}
    for metric_path, differences in sorted(metric_differences.items()):
        absolute = [abs(value) for value in differences]
        metrics[metric_path] = {
            "n": len(differences),
            "bias": round(sum(differences) / len(differences), 6),
            "mae": round(sum(absolute) / len(absolute), 6),
            "max_abs": round(max(absolute), 6),
        }
    return {
        "clean_matched_rows": matched_rows,
        "metrics": metrics,
        "note": "Control-minus-clean drift for matched synthetic stressor rows only.",
    }


def _stressor_group_payload(
    rows: Sequence[BenchmarkResultRow],
    clean_by_entry_id: Mapping[str, BenchmarkResultRow],
) -> dict[str, object]:
    severities = Counter(
        str(row["metadata"].get("stressor_severity"))
        for row in rows
        if isinstance(row.get("metadata"), Mapping)
    )
    return {
        "row_count": len(rows),
        "severity_counts": dict(sorted(severities.items())),
        "warning_contract": _warning_contract_for_rows(rows),
        "metric_missing_rates": _metric_missing_rates_for_rows(rows),
        "confidence_downgrade": _confidence_downgrade_for_rows(rows),
        "drift_vs_clean": _drift_vs_clean_for_rows(rows, clean_by_entry_id),
    }


def _stressor_aggregate(rows: Sequence[BenchmarkResultRow]) -> dict[str, object]:
    stressor_rows = _stressor_rows(rows)
    if not stressor_rows:
        return {}
    clean_by_entry_id = {
        row["entry_id"]: row
        for row in rows
        if isinstance(row.get("metadata"), Mapping)
        and not isinstance(row["metadata"].get("stressor_family"), str)
    }
    by_family: dict[str, list[BenchmarkResultRow]] = defaultdict(list)
    by_family_severity: dict[str, list[BenchmarkResultRow]] = defaultdict(list)
    for row in stressor_rows:
        metadata = row["metadata"]
        family = str(metadata.get("stressor_family"))
        severity = str(metadata.get("stressor_severity"))
        by_family[family].append(row)
        by_family_severity[f"{family}/{severity}"].append(row)
    return {
        "row_count": len(stressor_rows),
        "families": {
            family: _stressor_group_payload(group_rows, clean_by_entry_id)
            for family, group_rows in sorted(by_family.items())
        },
        "family_severities": {
            key: _stressor_group_payload(group_rows, clean_by_entry_id)
            for key, group_rows in sorted(by_family_severity.items())
        },
        "note": (
            "Synthetic stressor aggregates describe constructed recording transforms "
            "against included clean source rows; they are not universal device, room, "
            "codec, or population robustness evidence."
        ),
    }


def build_validation_report(run_dir: Path) -> dict[str, object]:
    """Build a structured validation report payload for one benchmark run."""
    metadata = cast(dict[str, Any], _read_json(run_dir / "metadata.json", {}))
    suite_name = metadata.get("suite")
    if not isinstance(suite_name, str) or suite_name not in suite_choices():
        raise ValueError(f"{run_dir} does not contain a supported benchmark suite")

    rows = cast(list[BenchmarkResultRow], _read_json(run_dir / "results.json", []))
    run_failures = cast(list[dict[str, object]], _read_json(run_dir / "failures.json", []))
    comparison = cast(
        ComparisonResult | dict[str, object],
        _read_json(run_dir / "comparison.json", {"status": "not_compared"}),
    )
    failures = cast(list[ComparisonFinding], comparison.get("failures", []))
    warnings = cast(list[ComparisonFinding], comparison.get("warnings", []))
    info = cast(list[ComparisonFinding], comparison.get("info", []))
    summary = comparison.get("summary", {})
    if not isinstance(summary, Mapping):
        summary = {}
    comparison_status = comparison.get("status")
    if not isinstance(comparison_status, str) or not comparison_status:
        comparison_status = "compared"

    expected_deviations = _findings_by_kind(failures, "gold_standard_deviation")
    baseline_drift = [
        finding
        for finding in (*failures, *warnings)
        if finding.get("kind") in {"metric_delta", "classification_flip", "new_classification"}
    ]

    return {
        "schema_version": "validation-report-v2",
        "run_dir": str(run_dir),
        "run_metadata": metadata,
        "suite": suite_name,
        "license_lane": suite_lane(suite_name),
        "comparison_status": comparison_status,
        "corpus_provenance": _corpus_provenance(suite_name),
        "validation_boundary": VALIDATION_BOUNDARY,
        "validation_scope": VALIDATION_SCOPE,
        "non_claims": list(NON_CLAIMS),
        "entry_validation_boundaries": _row_boundaries(rows),
        "counts": {
            "result_rows": len(rows),
            "run_failures": len(run_failures),
            "comparison_failures": len(failures),
            "comparison_warnings": len(warnings),
            "comparison_info": len(info),
            "summary_failure_count": summary.get("failure_count", len(failures)),
            "summary_warning_count": summary.get("warning_count", len(warnings)),
            "summary_info_count": summary.get("info_count", len(info)),
        },
        "expected_value_deviations": expected_deviations,
        "expected_value_aggregate": _expected_value_aggregate(rows, suite_name),
        "baseline_drift": baseline_drift,
        "pitch_reference_aggregate": _pitch_reference_aggregate(rows),
        "voice_quality_aggregate": _voice_quality_aggregate(rows),
        "warning_expectation_summary": _warning_expectation_summary(rows),
        "stressor_aggregate": _stressor_aggregate(rows),
        "evidence_tiers": _evidence_tiers(rows),
    }


def render_markdown(report: Mapping[str, object]) -> str:
    """Render a validation report payload as Markdown."""
    metadata = cast(Mapping[str, object], report["run_metadata"])
    counts = cast(Mapping[str, object], report["counts"])
    lines = [
        "# Validation Report",
        "",
        f"- Suite: {report['suite']}",
        f"- Run directory: `{report['run_dir']}`",
        f"- Timestamp: {metadata.get('timestamp', '<unknown>')}",
        f"- Git SHA: {cast(Mapping[str, object], metadata.get('git', {})).get('sha', '<unknown>')}",
        f"- License lane: {report['license_lane']}",
        f"- Comparison status: {report['comparison_status']}",
        f"- Validation boundary: {report['validation_boundary']}",
        "",
        "## Counts",
        "",
        f"- Result rows: {counts['result_rows']}",
        f"- Run failures: {counts['run_failures']}",
        f"- Comparison failures: {counts['comparison_failures']}",
        f"- Comparison warnings: {counts['comparison_warnings']}",
        f"- Comparison info: {counts['comparison_info']}",
        "",
        "## Validation Scope",
        "",
    ]
    scope = cast(Mapping[str, object], report.get("validation_scope", {}))
    for key in (
        "externally_anchored",
        "continuity_tested",
        "descriptive_only",
        "experimental",
    ):
        value = scope.get(key)
        if isinstance(value, str) and value:
            lines.append(f"- {key.replace('_', ' ').title()}: {value}")
    lines.extend(
        [
            "",
            "## Non-Claims",
            "",
        ]
    )
    non_claims = cast(Sequence[object], report.get("non_claims", ()))
    if non_claims:
        for claim in non_claims:
            if isinstance(claim, str) and claim:
                lines.append(f"- {claim}")
    else:
        lines.append("- None listed")

    lines.extend(
        [
            "",
            "## Corpus Provenance",
            "",
        ]
    )
    for row in cast(list[Mapping[str, object]], report["corpus_provenance"]):
        lines.append(
            "- "
            f"`{row['archive_key']}`: {row.get('license_spdx') or 'unknown'}; "
            f"redistribution={row.get('redistribution') or 'unknown'}; "
            f"url={row['url']}"
        )

    lines.extend(["", "## Expected-Value Deviations", ""])
    deviations = cast(list[Mapping[str, object]], report["expected_value_deviations"])
    if deviations:
        for finding in deviations:
            lines.append(
                "- "
                f"`{finding.get('entry_id')}` {finding.get('kind')}: {finding.get('metric')}: "
                f"expected {finding.get('expected')}, actual {finding.get('actual')}, "
                f"delta {finding.get('delta')} (allowed {finding.get('allowed')})"
            )
    else:
        lines.append("- None")

    aggregate = cast(Mapping[str, object], report.get("expected_value_aggregate", {}))
    if aggregate:
        lines.extend(["", "## Expected-Value Aggregate Statistics", ""])
        lines.append(f"- Rows with expected values: {aggregate.get('row_count')}")
        lines.append(f"- Metrics: {aggregate.get('metric_count')}")
        note = aggregate.get("note")
        if isinstance(note, str) and note:
            lines.append(f"- Note: {note}")
        aggregate_metrics = cast(
            Mapping[str, Mapping[str, object]],
            aggregate.get("metrics", {}),
        )
        if aggregate_metrics:
            for metric_name, stats in aggregate_metrics.items():
                rendered = (
                    f"- `{metric_name}`: n={stats.get('measured_count')}, "
                    f"missing={stats.get('missing_count')}, "
                    f"pass={stats.get('pass_count')}, fail={stats.get('fail_count')}, "
                    f"unchecked={stats.get('unchecked_count')}"
                )
                if "bias" in stats:
                    rendered += (
                        f", bias={stats.get('bias')}, mae={stats.get('mae')}, "
                        f"medae={stats.get('median_absolute_error')}, "
                        f"rmse={stats.get('rmse')}, max_abs={stats.get('max_abs_error')}"
                    )
                else:
                    rendered += ", no measured values"
                limits = stats.get("limits_of_agreement")
                if isinstance(limits, Mapping) and "lower" in limits and "upper" in limits:
                    rendered += f", loa=[{limits.get('lower')}, {limits.get('upper')}]"
                lines.append(rendered)

    lines.extend(["", "## Baseline Drift", ""])
    drift = cast(list[Mapping[str, object]], report["baseline_drift"])
    if drift:
        for finding in drift:
            metric = _finding_metric(finding) or "<classification>"
            lines.append(f"- `{finding.get('entry_id')}` {finding.get('kind')}: {metric}")
    else:
        lines.append("- None")

    lines.extend(["", "## Evidence Tiers", ""])
    tiers = cast(Mapping[str, str], report["evidence_tiers"])
    for metric, tier in sorted(tiers.items()):
        lines.append(f"- `{metric}`: {tier}")

    lines.extend(["", "## Entry Boundaries", ""])
    boundaries = cast(list[Mapping[str, str]], report["entry_validation_boundaries"])
    if boundaries:
        for boundary in boundaries:
            lines.append(f"- `{boundary['entry_id']}`: {boundary['boundary']}")
    else:
        lines.append("- None")

    pitch_reference = cast(
        Mapping[str, Mapping[str, object]],
        report.get("pitch_reference_aggregate", {}),
    )
    if pitch_reference:
        lines.extend(["", "## Pitch REF Frame Metrics", ""])
        for metric_name, stats in pitch_reference.items():
            lines.append(
                f"- `{metric_name}`: n={stats.get('n')}, "
                f"mean={stats.get('mean')}, max={stats.get('max')}"
            )
    voice_quality = cast(Mapping[str, object], report.get("voice_quality_aggregate", {}))
    if voice_quality:
        lines.extend(["", "## Voice-Quality Acoustic Metrics", ""])
        lines.append(f"- Rows: {voice_quality.get('row_count')}")
        metrics = cast(Mapping[str, Mapping[str, object]], voice_quality.get("metrics", {}))
        for metric_name, stats in metrics.items():
            lines.append(
                f"- `{metric_name}`: n={stats.get('n')}, "
                f"missing_rate={stats.get('missing_rate')}, "
                f"mean={stats.get('mean')}, min={stats.get('min')}, "
                f"max={stats.get('max')}, tier={stats.get('evidence_tier')}"
            )
        comparator_agreement = cast(
            Mapping[str, Mapping[str, object]],
            voice_quality.get("comparator_agreement", {}),
        )
        if comparator_agreement:
            lines.extend(["", "## Voice-Quality Comparator Agreement", ""])
            for comparator, payload in comparator_agreement.items():
                lines.append(f"- Comparator `{comparator}` rows: {payload.get('row_count')}")
                note = payload.get("note")
                if isinstance(note, str) and note:
                    lines.append(f"- Note: {note}")
                status_counts = cast(Mapping[str, object], payload.get("status_counts", {}))
                if status_counts:
                    rendered = ", ".join(
                        f"{status}={count}" for status, count in status_counts.items()
                    )
                    lines.append(f"- Statuses: {rendered}")
                issue_counts = cast(Mapping[str, object], payload.get("issue_counts", {}))
                if issue_counts:
                    rendered = ", ".join(
                        f"{issue}={count}" for issue, count in issue_counts.items()
                    )
                    lines.append(f"- Issues: {rendered}")
                comparator_metrics = cast(
                    Mapping[str, Mapping[str, object]],
                    payload.get("metrics", {}),
                )
                for metric_name, stats in comparator_metrics.items():
                    lines.append(
                        f"- `{metric_name}`: n={stats.get('measured_count')}, "
                        f"missing_rate={stats.get('missing_rate')}, "
                        f"pass={stats.get('pass_count')}, fail={stats.get('fail_count')}, "
                        f"unchecked={stats.get('unchecked_count')}, "
                        f"bias={stats.get('bias')}, mae={stats.get('mae')}, "
                        f"rmse={stats.get('rmse')}, max_abs={stats.get('max_abs_error')}"
                    )
        confidence = cast(Mapping[str, object], voice_quality.get("confidence_counts", {}))
        if confidence:
            rendered = ", ".join(f"{key}={value}" for key, value in confidence.items())
            lines.append(f"- Confidence: {rendered}")
        warnings = cast(Mapping[str, object], voice_quality.get("warning_counts", {}))
        if warnings:
            rendered = ", ".join(f"{key}={value}" for key, value in warnings.items())
            lines.append(f"- Warnings: {rendered}")
    warning_summary = cast(Mapping[str, object], report.get("warning_expectation_summary", {}))
    if warning_summary:
        lines.extend(["", "## Warning Expectations", ""])
        lines.append(f"- Checked rows: {warning_summary.get('checked_rows')}")
        lines.append(f"- Passing rows: {warning_summary.get('passing_rows')}")
        lines.append(f"- Missing reasons: {warning_summary.get('missing_reason_count')}")
        lines.append(f"- Unexpected reasons: {warning_summary.get('unexpected_reason_count')}")
        reason_counts = cast(
            Mapping[str, object],
            warning_summary.get("expected_reason_counts", {}),
        )
        if reason_counts:
            rendered = ", ".join(f"{key}={value}" for key, value in reason_counts.items())
            lines.append(f"- Expected reasons: {rendered}")
    stressors = cast(Mapping[str, object], report.get("stressor_aggregate", {}))
    if stressors:
        lines.extend(["", "## Synthetic Stressor Aggregates", ""])
        lines.append(f"- Rows: {stressors.get('row_count')}")
        note = stressors.get("note")
        if isinstance(note, str) and note:
            lines.append(f"- Note: {note}")
        families = cast(Mapping[str, Mapping[str, object]], stressors.get("families", {}))
        for family, payload in families.items():
            warning_contract = cast(
                Mapping[str, object],
                payload.get("warning_contract", {}),
            )
            missing = cast(
                Mapping[str, object],
                payload.get("metric_missing_rates", {}),
            ).get("overall", {})
            confidence = cast(
                Mapping[str, object],
                payload.get("confidence_downgrade", {}),
            )
            drift = cast(Mapping[str, object], payload.get("drift_vs_clean", {}))
            lines.append(
                "- "
                f"`{family}`: rows={payload.get('row_count')}, "
                f"warning_recall={warning_contract.get('recall', 'n/a')}, "
                f"warning_precision={warning_contract.get('precision', 'n/a')}, "
                f"missing_rate={cast(Mapping[str, object], missing).get('missing_rate')}, "
                f"downgrade_rate={confidence.get('downgrade_rate')}, "
                f"clean_matched_rows={drift.get('clean_matched_rows')}"
            )
    lines.append("")
    return "\n".join(lines)


def write_validation_report(
    run_dir: Path,
    *,
    json_path: Path | None = None,
    markdown_path: Path | None = None,
) -> dict[str, object]:
    """Build and write JSON/Markdown validation reports."""
    report = build_validation_report(run_dir)
    json_destination = json_path or (run_dir / "validation-report.json")
    markdown_destination = markdown_path or (run_dir / "validation-report.md")
    write_json(json_destination, report)
    markdown_destination.parent.mkdir(parents=True, exist_ok=True)
    markdown_destination.write_text(render_markdown(report))
    return report


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("--json", dest="json_path", type=Path)
    parser.add_argument("--markdown", dest="markdown_path", type=Path)
    args = parser.parse_args(argv)
    write_validation_report(
        args.run_dir,
        json_path=args.json_path,
        markdown_path=args.markdown_path,
    )


if __name__ == "__main__":
    main()
