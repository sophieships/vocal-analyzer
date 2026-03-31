"""Run the local benchmark harness and emit structured artifacts."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from benchmarks.controls import DERIVED_CONTROLS, control_path, generate_controls
from benchmarks.history import append_history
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
    if per_vowel is not None:
        aggregate = per_vowel["aggregate"]
        classifications.update(
            {
                "f1_per_vowel": F1_RANGES.classify(aggregate["f1_median"]),
                "f2_per_vowel": F2_RANGES.classify(aggregate["f2_median"]),
                "f3_per_vowel": F3_RANGES.classify(aggregate["f3_median"]),
            }
        )
    return classifications


def _run_public_entries() -> list[dict[str, object]]:
    normalized = normalize_manifest(PUBLIC_SEED_MANIFEST)
    rows: list[dict[str, object]] = []
    for entry in PUBLIC_SEED_MANIFEST.entries:
        path = Path(normalized[entry.entry_id])
        result_obj = analyze_file(path)
        result = result_obj.to_dict()
        insights = interpret_result(result_obj)
        summary = generate_summary(result_obj, insights)
        rows.append(
            {
                "entry_id": entry.entry_id,
                "dataset": entry.dataset,
                "bucket": entry.bucket,
                "speaker_id": entry.speaker_id,
                "source_kind": "public",
                "analysis_path": str(path),
                "analysis_modes": result["formants"].get("available_modes", []),
                "metadata": asdict(entry),
                "result": result,
                "classifications": _classifications(result),
                "summary": summary,
                "insight_count": len(insights),
            }
        )
    return rows


def _run_controls() -> list[dict[str, object]]:
    generate_controls()
    rows: list[dict[str, object]] = []
    for control in DERIVED_CONTROLS:
        path = control_path(control)
        result_obj = analyze_file(path)
        result = result_obj.to_dict()
        insights = interpret_result(result_obj)
        summary = generate_summary(result_obj, insights)
        rows.append(
            {
                "entry_id": control.control_id,
                "dataset": "derived_controls",
                "bucket": "edge_controls",
                "speaker_id": control.base_entry_id,
                "source_kind": "derived",
                "analysis_path": str(path),
                "analysis_modes": result["formants"].get("available_modes", []),
                "metadata": asdict(control),
                "result": result,
                "classifications": _classifications(result),
                "summary": summary,
                "insight_count": len(insights),
            }
        )
    return rows


def run_public_suite() -> Path:
    """Run the public benchmark suite and write structured artifacts."""
    ensure_layout()
    timestamp = now_utc()
    git = git_metadata()
    run_dir = RUNS_DIR / f"{timestamp_slug(timestamp)}-{git['short_sha']}"
    run_dir.mkdir(parents=True, exist_ok=True)

    rows = _run_public_entries() + _run_controls()
    metadata = {
        "timestamp": timestamp.isoformat(),
        "suite": PUBLIC_SEED_MANIFEST.name,
        "baseline_version": PUBLIC_SEED_MANIFEST.version,
        "git": git,
        "environment": environment_metadata(),
        "artifact_dir": str(run_dir),
    }
    summary = summarize_results(rows)

    write_json(run_dir / "metadata.json", metadata)
    write_json(run_dir / "results.json", rows)
    write_json(
        run_dir / "comparison.json",
        {"status": "not_run", "summary": "comparison added later"},
    )
    (run_dir / "summary.md").write_text(render_summary_markdown(metadata, summary))
    append_history(
        {
            "mode": "run",
            "timestamp": metadata["timestamp"],
            "suite": metadata["suite"],
            "baseline_version": metadata["baseline_version"],
            "branch": git["branch"],
            "short_sha": git["short_sha"],
            "dirty": git["dirty"],
            "machine": metadata["environment"]["machine"],
            "python_version": metadata["environment"]["python_version"],
            "parselmouth_version": metadata["environment"]["parselmouth_version"],
            "pass_count": summary["total_files"],
            "warn_count": 0,
            "fail_count": 0,
            "artifact_dir": str(run_dir),
        }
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
