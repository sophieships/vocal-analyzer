"""Run the local benchmark harness and emit structured artifacts."""

from __future__ import annotations

import argparse
import json
import logging
import traceback
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import TypeVar, cast

from benchmarks.controls import (
    DERIVED_CONTROLS,
    control_path,
    controls_for_subset,
    generate_selected_controls,
)
from benchmarks.history import append_history, build_history_record
from benchmarks.models import (
    AnalysisPayload,
    BenchmarkEntryMetadata,
    BenchmarkFailureRow,
    BenchmarkResultRow,
    BenchmarkSourceKind,
    ComparisonPlaceholder,
    RunMetadata,
)
from benchmarks.normalize import normalize_manifest
from benchmarks.paths import RUNS_DIR, ensure_layout
from benchmarks.reporting import (
    environment_metadata,
    git_metadata,
    now_utc,
    render_summary_markdown,
    summarize_results,
    timestamp_slug,
    write_json,
)
from benchmarks.suites import (
    history_suite_name,
    manifest_for_subset,
    subset_choices,
    suite_choices,
)
from vocal_analyzer.engine.analyzer import analyze_file
from vocal_analyzer.models.ranges import (
    F1_RANGES,
    F2_RANGES,
    F3_RANGES,
    HNR_RANGES,
    PITCH_RANGES,
    PITCH_VARIABILITY_RANGES,
)
from vocal_analyzer.summaries.interpreter import generate_summary, interpret_result

T = TypeVar("T")
logger = logging.getLogger(__name__)


def _metric_value(payload: Mapping[str, object], key: str) -> float | None:
    value = payload.get(key)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _classifications(result: AnalysisPayload) -> dict[str, str]:
    classifications = {
        "pitch": PITCH_RANGES.classify(result["pitch"]["median"]),
        "pitch_variability": PITCH_VARIABILITY_RANGES.classify(result["pitch"]["std_dev"]),
        "f1": F1_RANGES.classify(result["formants"]["f1_median"]),
        "f2": F2_RANGES.classify(result["formants"]["f2_median"]),
        "hnr": HNR_RANGES.classify(result["harmonicity"]["mean_hnr_db"]),
    }
    f3_value = _metric_value(result["formants"], "f3_median")
    if f3_value is not None:
        classifications["f3"] = F3_RANGES.classify(f3_value)
    per_vowel = result["formants"].get("per_vowel")
    aggregate = per_vowel.get("aggregate") if isinstance(per_vowel, dict) else None
    if isinstance(aggregate, dict):
        f1_per_vowel = _metric_value(aggregate, "f1_median")
        f2_per_vowel = _metric_value(aggregate, "f2_median")
        f3_per_vowel = _metric_value(aggregate, "f3_median")
        if f1_per_vowel is not None:
            classifications["f1_per_vowel"] = F1_RANGES.classify(f1_per_vowel)
        if f2_per_vowel is not None:
            classifications["f2_per_vowel"] = F2_RANGES.classify(f2_per_vowel)
        if f3_per_vowel is not None:
            classifications["f3_per_vowel"] = F3_RANGES.classify(f3_per_vowel)
    return classifications


def _build_result_row(
    *,
    entry_id: str,
    dataset: str,
    bucket: str,
    speaker_id: str,
    source_kind: BenchmarkSourceKind,
    path: Path,
    metadata: BenchmarkEntryMetadata,
    result: AnalysisPayload,
    insights: list[object],
    summary: str,
) -> BenchmarkResultRow:
    return {
        "entry_id": entry_id,
        "dataset": dataset,
        "bucket": bucket,
        "speaker_id": speaker_id,
        "source_kind": source_kind,
        "analysis_path": str(path),
        "analysis_modes": result["formants"].get("available_modes", []),
        "metadata": dict(metadata),
        "result": result,
        "classifications": _classifications(result),
        "summary": summary,
        "insight_count": len(insights),
    }


def _build_failure_row(
    *,
    entry_id: str,
    dataset: str,
    bucket: str,
    speaker_id: str,
    source_kind: BenchmarkSourceKind,
    path: Path,
    error: Exception,
) -> BenchmarkFailureRow:
    traceback_text = "".join(
        traceback.format_exception(type(error), error, error.__traceback__)
    )
    return {
        "entry_id": entry_id,
        "dataset": dataset,
        "bucket": bucket,
        "speaker_id": speaker_id,
        "source_kind": source_kind,
        "analysis_path": str(path),
        "error_type": type(error).__name__,
        "error": str(error),
        "traceback": traceback_text,
    }


def _analyze_target(
    *,
    entry_id: str,
    dataset: str,
    bucket: str,
    speaker_id: str,
    source_kind: BenchmarkSourceKind,
    path: Path,
    metadata: BenchmarkEntryMetadata,
) -> tuple[BenchmarkResultRow | None, BenchmarkFailureRow | None]:
    try:
        result_obj = analyze_file(path)
        result = cast(AnalysisPayload, result_obj.to_dict())
        insights = interpret_result(result_obj)
        summary = generate_summary(result_obj, insights)
    except Exception as exc:  # pragma: no cover - exercised through callers
        logger.warning(
            "Benchmark entry failed: %s (%s)",
            entry_id,
            path,
            exc_info=True,
        )
        return None, _build_failure_row(
            entry_id=entry_id,
            dataset=dataset,
            bucket=bucket,
            speaker_id=speaker_id,
            source_kind=source_kind,
            path=path,
            error=exc,
        )
    return _build_result_row(
        entry_id=entry_id,
        dataset=dataset,
        bucket=bucket,
        speaker_id=speaker_id,
        source_kind=source_kind,
        path=path,
        metadata=metadata,
        result=result,
        insights=insights,
        summary=summary,
    ), None


def _run_targets(
    targets: list[T],
    *,
    path_for: Callable[[T], Path],
    entry_id_for: Callable[[T], str],
    dataset_for: Callable[[T], str],
    bucket_for: Callable[[T], str],
    speaker_id_for: Callable[[T], str],
    source_kind: BenchmarkSourceKind,
    metadata_for: Callable[[T], BenchmarkEntryMetadata],
) -> tuple[list[BenchmarkResultRow], list[BenchmarkFailureRow]]:
    rows: list[BenchmarkResultRow] = []
    failures: list[BenchmarkFailureRow] = []
    for target in targets:
        row, failure = _analyze_target(
            entry_id=entry_id_for(target),
            dataset=dataset_for(target),
            bucket=bucket_for(target),
            speaker_id=speaker_id_for(target),
            source_kind=source_kind,
            path=path_for(target),
            metadata=metadata_for(target),
        )
        if row is not None:
            rows.append(row)
        if failure is not None:
            failures.append(failure)
    return rows, failures


def _run_manifest_entries(
    manifest,
    *,
    source_kind: BenchmarkSourceKind,
) -> tuple[list[BenchmarkResultRow], list[BenchmarkFailureRow]]:
    normalized = normalize_manifest(manifest)
    return _run_targets(
        list(manifest.entries),
        path_for=lambda entry: Path(normalized[entry.entry_id]),
        entry_id_for=lambda entry: entry.entry_id,
        dataset_for=lambda entry: entry.dataset,
        bucket_for=lambda entry: entry.bucket,
        speaker_id_for=lambda entry: entry.speaker_id,
        source_kind=source_kind,
        metadata_for=lambda entry: cast(BenchmarkEntryMetadata, asdict(entry)),
    )


def _run_controls(subset: str) -> tuple[list[BenchmarkResultRow], list[BenchmarkFailureRow]]:
    selected_controls = DERIVED_CONTROLS if subset == "all" else controls_for_subset(subset)
    generate_selected_controls(selected_controls)
    return _run_targets(
        list(selected_controls),
        path_for=control_path,
        entry_id_for=lambda control: control.control_id,
        dataset_for=lambda _control: "derived_controls",
        bucket_for=lambda _control: "edge_controls",
        speaker_id_for=lambda control: control.base_entry_id,
        source_kind="derived",
        metadata_for=lambda control: cast(BenchmarkEntryMetadata, asdict(control)),
    )


def _manifest_for_run(suite_name: str, subset: str):
    return manifest_for_subset(suite_name, subset)


def _source_kind_for_suite(suite_name: str) -> BenchmarkSourceKind:
    return "private" if suite_name == "private-local" else "public"


def run_suite(suite_name: str = "public-seed", *, subset: str = "all") -> Path:
    """Run one named benchmark suite and write structured artifacts."""
    ensure_layout()
    manifest = _manifest_for_run(suite_name, subset)
    timestamp = now_utc()
    git = git_metadata()
    run_dir = RUNS_DIR / f"{timestamp_slug(timestamp)}-{git['short_sha']}"
    run_dir.mkdir(parents=True, exist_ok=True)

    manifest_rows, manifest_failures = _run_manifest_entries(
        manifest,
        source_kind=_source_kind_for_suite(suite_name),
    )
    control_rows: list[BenchmarkResultRow] = []
    control_failures: list[BenchmarkFailureRow] = []
    if suite_name == "public-seed":
        control_rows, control_failures = _run_controls(subset)
    rows = manifest_rows + control_rows
    failures = manifest_failures + control_failures
    metadata: RunMetadata = {
        "timestamp": timestamp.isoformat(),
        "suite": suite_name,
        "subset": subset,
        "baseline_version": manifest.version,
        "git": git,
        "environment": environment_metadata(),
        "artifact_dir": str(run_dir),
    }
    summary = summarize_results(rows, failures)

    write_json(run_dir / "metadata.json", metadata)
    write_json(run_dir / "results.json", rows)
    write_json(run_dir / "failures.json", failures)
    write_json(
        run_dir / "comparison.json",
        cast(ComparisonPlaceholder, {"status": "not_run", "summary": "comparison added later"}),
    )
    (run_dir / "summary.md").write_text(render_summary_markdown(metadata, summary, failures))
    append_history(
        build_history_record(
            mode="run",
            timestamp=metadata["timestamp"],
            suite=history_suite_name(suite_name, subset),
            baseline_version=metadata["baseline_version"],
            git=git,
            environment=metadata["environment"],
            pass_count=summary["passed_files"],
            warn_count=0,
            fail_count=summary["failed_files"],
            artifact_dir=str(run_dir),
        )
    )
    return run_dir


def run_public_suite() -> Path:
    """Backward-compatible wrapper for the public full-suite run."""
    return run_suite("public-seed", subset="all")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--suite",
        choices=suite_choices(),
        default="public-seed",
        help="Benchmark suite to run.",
    )
    parser.add_argument(
        "--subset",
        choices=subset_choices(),
        default="all",
        help="Optional suite subset to run.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the run metadata as JSON after completion.",
    )
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        run_dir = run_suite(args.suite, subset=args.subset)
        payload = {"run_dir": str(run_dir)}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(run_dir)
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
