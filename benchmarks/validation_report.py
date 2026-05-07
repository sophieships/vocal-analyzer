"""Render reviewable validation reports from benchmark artifacts."""

from __future__ import annotations

import argparse
import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from benchmarks.models import BenchmarkResultRow, ComparisonFinding, ComparisonResult
from benchmarks.reporting import write_json
from benchmarks.suites import get_suite_manifest, suite_choices, suite_lane
from benchmarks.tolerances import METRIC_TOLERANCES

VALIDATION_BOUNDARY = (
    "Acoustic benchmark evidence only. These reports do not claim perceptual, "
    "listener, gender-classification, or clinical validation."
)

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
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _voice_quality_aggregate(
    rows: Sequence[BenchmarkResultRow],
) -> dict[str, object]:
    metric_paths = (
        "voice_quality.cpps_db",
        "harmonicity.mean_hnr_db",
        "voice_quality.residual_h1_db",
        "voice_quality.corrected_h1_h2_db",
        "voice_quality.raw_h1_h2_db",
        "voice_quality.h1_a3_db",
        "voice_quality.alpha_ratio_db",
    )
    voice_rows = [
        row
        for row in rows
        if "voice_quality_anchor" in set(row.get("metadata", {}).get("tags", []))
    ]
    if not voice_rows:
        return {}

    metrics: dict[str, dict[str, float | int]] = {}
    for path in metric_paths:
        values = [
            value
            for row in voice_rows
            if (value := _numeric_metric(row, path)) is not None
        ]
        missing_count = len(voice_rows) - len(values)
        payload: dict[str, float | int] = {
            "n": len(values),
            "missing_count": missing_count,
            "missing_rate": round(missing_count / len(voice_rows), 6),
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
        "confidence_counts": dict(sorted(confidence_counts.items())),
        "warning_counts": dict(sorted(warning_counts.items())),
    }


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
        "schema_version": "validation-report-v1",
        "run_dir": str(run_dir),
        "run_metadata": metadata,
        "suite": suite_name,
        "license_lane": suite_lane(suite_name),
        "comparison_status": comparison_status,
        "corpus_provenance": _corpus_provenance(suite_name),
        "validation_boundary": VALIDATION_BOUNDARY,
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
        "baseline_drift": baseline_drift,
        "pitch_reference_aggregate": _pitch_reference_aggregate(rows),
        "voice_quality_aggregate": _voice_quality_aggregate(rows),
        "warning_expectation_summary": _warning_expectation_summary(rows),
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
        "## Corpus Provenance",
        "",
    ]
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
                f"mean={stats.get('mean')}, min={stats.get('min')}, max={stats.get('max')}"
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
