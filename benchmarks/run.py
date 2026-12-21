"""Run the local benchmark harness and emit structured artifacts."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import traceback
from collections.abc import Callable, Mapping
from dataclasses import asdict, replace
from pathlib import Path
from typing import TypeVar, cast

from benchmarks._staging import cleanup_staging_dir, prepare_staging_dir, staging_run_dir
from benchmarks.controls import (
    DERIVED_CONTROLS,
    control_metadata,
    control_path,
    controls_for_subset,
    generate_selected_controls,
)
from benchmarks.history import append_history, build_history_record
from benchmarks.models import ComparisonPlaceholder, RunMetadata, suite_lane
from benchmarks.normalize import normalize_manifest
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
    corridor_choices,
    history_suite_name,
    manifest_for_subset,
    subset_choices,
    suite_choices,
)
from benchmarks.validation import arctic_egg, ptdb_tug, svd, svd_reference, vocadito, world_resynth
from vocal_analyzer.benchmark_reader.baselines import as_corridor
from vocal_analyzer.benchmark_reader.models import (
    BenchmarkEntryMetadata,
    BenchmarkFailureRow,
    BenchmarkResultRow,
    BenchmarkSourceKind,
)
from vocal_analyzer.benchmark_reader.paths import RUNS_DIR, ensure_layout
from vocal_analyzer.benchmark_reader.result_payloads import AnalysisPayload
from vocal_analyzer.engine.analyzer import AnalysisConfig, NoVoicedAudioError, analyze_file
from vocal_analyzer.models.ranges import (
    FORMANT_DISPERSION_RANGES,
    PITCH_RANGES,
)
from vocal_analyzer.summaries.interpreter import generate_summary
from vocal_analyzer.summaries.metric_registry import build_metric_displays

T = TypeVar("T")
logger = logging.getLogger(__name__)
# The benchmark runs production's preprocessing step (downsampling to 16 kHz)
# so the baselines validate the rate production analyses at; normalize.py writes the
# corpus at that rate and preprocessing then passes it through. Decision 3 of the
# 2026-10-24 architecture design moved the benchmarks from 44.1 kHz with preprocessing
# off to this configuration. The ceiling search stays off, unlike production.
BENCHMARK_ANALYSIS_CONFIG = AnalysisConfig(optimize_formant_ceiling=False)
# The corridor-on leg overrides exactly one field, so a corridor-on/corridor-off
# *config* delta is attributable to the corridor alone.
# Enabling the search is a request: prepare_formant_analysis
# falls back to the heuristic ceiling per entry (too few voiced frames, or every
# candidate failing) and analysis is skipped below LOW_SAMPLE_RATE_SKIP_HZ;
# FormantResult.ceiling_search_ran records whether the search ran. A row identical
# across legs may mean the corridor never engaged, not that it agreed.
CORRIDOR_ON_ANALYSIS_CONFIG = replace(BENCHMARK_ANALYSIS_CONFIG, optimize_formant_ceiling=True)


def analysis_config_for_corridor(corridor: str) -> AnalysisConfig:
    """Return the pinned benchmark config for one corridor ceiling-search mode."""
    return (
        CORRIDOR_ON_ANALYSIS_CONFIG if as_corridor(corridor) == "on" else BENCHMARK_ANALYSIS_CONFIG
    )


def _metric_value(payload: Mapping[str, object], key: str) -> float | None:
    value = payload.get(key)
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _classifications(result: AnalysisPayload) -> dict[str, str]:
    classifications: dict[str, str] = {}
    pitch = result.get("pitch")
    if isinstance(pitch, Mapping):
        median = _metric_value(pitch, "median")
        if median is not None and median > 0:
            classifications["pitch"] = PITCH_RANGES.classify(median)
    formants = result.get("formants")
    if not isinstance(formants, Mapping):
        return classifications
    dispersion = _metric_value(formants, "formant_dispersion_hz")
    if dispersion is None:
        whole = formants.get("whole_recording")
        if isinstance(whole, Mapping):
            dispersion = _metric_value(whole, "formant_dispersion_hz")
    if dispersion is not None:
        classifications["formant_dispersion"] = FORMANT_DISPERSION_RANGES.classify(dispersion)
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
    metric_count: int,
    summary: str,
) -> BenchmarkResultRow:
    metadata_payload = dict(metadata)
    expected_warnings = metadata_payload.get("expected_warnings")
    if isinstance(expected_warnings, frozenset):
        metadata_payload["expected_warnings"] = sorted(expected_warnings)
    return {
        "entry_id": entry_id,
        "dataset": dataset,
        "bucket": bucket,
        "speaker_id": speaker_id,
        "source_kind": source_kind,
        "analysis_path": str(path),
        "analysis_modes": result["formants"].get("available_modes", []),
        "metadata": metadata_payload,
        "result": result,
        "classifications": _classifications(result),
        "summary": summary,
        "insight_count": metric_count,
    }


def _attach_reference_metrics(
    *,
    result: AnalysisPayload,
    metadata: BenchmarkEntryMetadata,
    path: Path,
) -> None:
    """Attach benchmark-only external-reference metrics when sidecars exist."""
    reference_source = metadata.get("reference_source")
    if not isinstance(reference_source, Mapping):
        return
    kind = reference_source.get("kind")
    if kind == "laryngograph_f0_track":
        result["pitch_reference"] = ptdb_tug.evaluate_reference_pitch(path)
    elif kind == world_resynth.REFERENCE_KIND:
        result["pitch_reference"] = world_resynth.evaluate_imposed_pitch(path)
    elif kind == vocadito.REFERENCE_KIND:
        result["pitch_reference"] = vocadito.evaluate_reference_pitch(path)
    elif kind == arctic_egg.REFERENCE_KIND:
        result["pitch_reference"] = arctic_egg.evaluate_reference_pitch(
            path, dict(reference_source)
        )
    elif kind == svd.REFERENCE_KIND:
        result["pitch_reference"] = svd_reference.evaluate_reference_pitch(path)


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
    traceback_text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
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
    config: AnalysisConfig,
) -> tuple[BenchmarkResultRow | None, BenchmarkFailureRow | None]:
    try:
        try:
            result_obj = analyze_file(path, config=config)
        except NoVoicedAudioError:
            if dataset != "pvqd":
                raise
            from benchmarks.perception.pvqd_voice_quality import unvoiced_analysis

            result_obj = unvoiced_analysis(path, config)
        result = cast(AnalysisPayload, result_obj.to_dict())
        _attach_reference_metrics(result=result, metadata=metadata, path=path)
        metric_displays = build_metric_displays(result_obj)
        summary = generate_summary(result_obj)
    except MemoryError:
        raise
    except Exception as exc:  # report per-entry failures  # pragma: no cover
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
        metric_count=len(metric_displays),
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
    config: AnalysisConfig,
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
            config=config,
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
    config: AnalysisConfig,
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
        config=config,
    )


def _run_controls(
    subset: str,
    *,
    config: AnalysisConfig,
) -> tuple[list[BenchmarkResultRow], list[BenchmarkFailureRow]]:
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
        metadata_for=lambda control: cast(BenchmarkEntryMetadata, control_metadata(control)),
        config=config,
    )


def _manifest_for_run(suite_name: str, subset: str):
    return manifest_for_subset(suite_name, subset)


def run_suite(
    suite_name: str = "public-seed",
    *,
    subset: str = "all",
    corridor: str = "off",
    analysis_override: dict[str, float] | None = None,
) -> Path:
    """Run one named benchmark suite and write structured artifacts.

    ``analysis_override`` records an in-process setting change made by the
    caller in the run metadata, which keeps the run from being blessed.
    """
    ensure_layout()
    corridor_mode = as_corridor(corridor)
    config = analysis_config_for_corridor(corridor_mode)
    manifest = _manifest_for_run(suite_name, subset)
    lane = suite_lane(suite_name, manifest)
    timestamp = now_utc()
    git = git_metadata()
    run_dir = RUNS_DIR / f"{timestamp_slug(timestamp)}-{git['short_sha']}"
    staging_dir = staging_run_dir(run_dir)

    manifest_rows, manifest_failures = _run_manifest_entries(
        manifest,
        source_kind="private" if lane == "private-local" else "public",
        config=config,
    )
    control_rows: list[BenchmarkResultRow] = []
    control_failures: list[BenchmarkFailureRow] = []
    if suite_name == "public-seed":
        control_rows, control_failures = _run_controls(subset, config=config)
    rows = manifest_rows + control_rows
    failures = manifest_failures + control_failures
    metadata: RunMetadata = {
        "timestamp": timestamp.isoformat(),
        "suite": suite_name,
        "subset": subset,
        "corridor": corridor_mode,
        "baseline_version": manifest.version,
        "git": git,
        "environment": environment_metadata(),
        "artifact_dir": str(run_dir),
    }
    if analysis_override is not None:
        metadata["analysis_override"] = analysis_override
    summary = summarize_results(rows, failures)

    try:
        # The final rename publishes `run_dir` atomically, but the files written
        # inside staging are only scratch state until that publish step succeeds.
        prepare_staging_dir(staging_dir)
        write_json(staging_dir / "metadata.json", metadata)
        write_json(staging_dir / "results.json", rows)
        write_json(staging_dir / "failures.json", failures)
        write_json(
            staging_dir / "comparison.json",
            cast(ComparisonPlaceholder, {"status": "not_run", "summary": "comparison added later"}),
        )
        (staging_dir / "summary.md").write_text(
            render_summary_markdown(metadata, summary, failures, lane=lane)
        )
        append_history(
            build_history_record(
                mode="run",
                timestamp=metadata["timestamp"],
                suite=history_suite_name(suite_name, subset, corridor=corridor_mode),
                baseline_version=metadata["baseline_version"],
                git=git,
                environment=metadata["environment"],
                pass_count=summary["passed_files"],
                warn_count=0,
                fail_count=summary["failed_files"],
                artifact_dir=str(run_dir),
            )
        )
        os.rename(staging_dir, run_dir)
    finally:
        cleanup_staging_dir(staging_dir)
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
        "--corridor",
        choices=corridor_choices(),
        default="off",
        help=(
            "Formant ceiling-search mode. 'off' (default) keeps the pinned "
            "continuity legs; 'on' enables AnalysisConfig.optimize_formant_ceiling "
            "while every other benchmark config field stays pinned. Recorded in "
            "metadata.json so comparison can match a run to its own leg."
        ),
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
        run_dir = run_suite(args.suite, subset=args.subset, corridor=args.corridor)
        payload = {"run_dir": str(run_dir)}
        if args.json:
            print(json.dumps(payload, indent=2))
        else:
            print(run_dir)
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    # Stdout carries the run payload, so send the log to stderr. INFO is what
    # makes per-archive download timings visible in CI: without them a slow
    # corpus mirror looks like a silent hang (run 35283262158).
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(levelname)s %(name)s: %(message)s",
    )
    main()
