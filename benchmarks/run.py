"""Run the local benchmark harness and emit structured artifacts."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict
from pathlib import Path
from typing import TypeVar

from benchmarks.controls import DERIVED_CONTROLS, control_path, generate_controls
from benchmarks.history import append_history, build_history_record
from benchmarks.manifest_public import PUBLIC_SEED_MANIFEST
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


def _classifications(result: dict[str, object]) -> dict[str, str]:
    classifications = {
        "pitch": PITCH_RANGES.classify(result["pitch"]["median"]),
        "pitch_variability": PITCH_VARIABILITY_RANGES.classify(result["pitch"]["std_dev"]),
        "f1": F1_RANGES.classify(result["formants"]["f1_median"]),
        "f2": F2_RANGES.classify(result["formants"]["f2_median"]),
        "f3": F3_RANGES.classify(result["formants"]["f3_median"]),
        "hnr": HNR_RANGES.classify(result["harmonicity"]["mean_hnr_db"]),
    }
    per_vowel = result["formants"].get("per_vowel")
    aggregate = per_vowel.get("aggregate") if isinstance(per_vowel, dict) else None
    if isinstance(aggregate, dict):
        classifications.update(
            {
                "f1_per_vowel": F1_RANGES.classify(aggregate["f1_median"]),
                "f2_per_vowel": F2_RANGES.classify(aggregate["f2_median"]),
                "f3_per_vowel": F3_RANGES.classify(aggregate["f3_median"]),
            }
        )
    return classifications


def _build_result_row(
    *,
    entry_id: str,
    dataset: str,
    bucket: str,
    speaker_id: str,
    source_kind: str,
    path: Path,
    metadata: Mapping[str, object],
    result: dict[str, object],
    insights: list[object],
    summary: str,
) -> dict[str, object]:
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
    source_kind: str,
    path: Path,
    error: Exception,
) -> dict[str, object]:
    return {
        "entry_id": entry_id,
        "dataset": dataset,
        "bucket": bucket,
        "speaker_id": speaker_id,
        "source_kind": source_kind,
        "analysis_path": str(path),
        "error_type": type(error).__name__,
        "error": str(error),
    }


def _analyze_target(
    *,
    entry_id: str,
    dataset: str,
    bucket: str,
    speaker_id: str,
    source_kind: str,
    path: Path,
    metadata: Mapping[str, object],
) -> tuple[dict[str, object] | None, dict[str, object] | None]:
    try:
        result_obj = analyze_file(path)
        result = result_obj.to_dict()
        insights = interpret_result(result_obj)
        summary = generate_summary(result_obj, insights)
    except Exception as exc:  # pragma: no cover - exercised through callers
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
    source_kind: str,
    metadata_for: Callable[[T], Mapping[str, object]],
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    rows: list[dict[str, object]] = []
    failures: list[dict[str, object]] = []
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


def _run_public_entries() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    normalized = normalize_manifest(PUBLIC_SEED_MANIFEST)
    return _run_targets(
        list(PUBLIC_SEED_MANIFEST.entries),
        path_for=lambda entry: Path(normalized[entry.entry_id]),
        entry_id_for=lambda entry: entry.entry_id,
        dataset_for=lambda entry: entry.dataset,
        bucket_for=lambda entry: entry.bucket,
        speaker_id_for=lambda entry: entry.speaker_id,
        source_kind="public",
        metadata_for=asdict,
    )


def _run_controls() -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    generate_controls()
    return _run_targets(
        list(DERIVED_CONTROLS),
        path_for=control_path,
        entry_id_for=lambda control: control.control_id,
        dataset_for=lambda _control: "derived_controls",
        bucket_for=lambda _control: "edge_controls",
        speaker_id_for=lambda control: control.base_entry_id,
        source_kind="derived",
        metadata_for=asdict,
    )


def run_public_suite() -> Path:
    """Run the public benchmark suite and write structured artifacts."""
    ensure_layout()
    timestamp = now_utc()
    git = git_metadata()
    run_dir = RUNS_DIR / f"{timestamp_slug(timestamp)}-{git['short_sha']}"
    run_dir.mkdir(parents=True, exist_ok=True)

    public_rows, public_failures = _run_public_entries()
    control_rows, control_failures = _run_controls()
    rows = public_rows + control_rows
    failures = public_failures + control_failures
    metadata = {
        "timestamp": timestamp.isoformat(),
        "suite": PUBLIC_SEED_MANIFEST.name,
        "baseline_version": PUBLIC_SEED_MANIFEST.version,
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
        {"status": "not_run", "summary": "comparison added later"},
    )
    (run_dir / "summary.md").write_text(render_summary_markdown(metadata, summary, failures))
    append_history(
        build_history_record(
            mode="run",
            timestamp=metadata["timestamp"],
            suite=metadata["suite"],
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


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the run metadata as JSON after completion.",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    run_dir = run_public_suite()
    payload = {"run_dir": str(run_dir)}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(run_dir)


if __name__ == "__main__":
    main()
