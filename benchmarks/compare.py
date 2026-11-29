"""Bless, compare, and check the stability of benchmark runs."""

from __future__ import annotations

import argparse
import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import cast

from benchmarks.history import append_history, build_history_record
from benchmarks.models import ExactRowMismatch, RunMetadata, StabilityResult
from benchmarks.reporting import write_json
from benchmarks.run import run_suite
from benchmarks.suites import corridor_choices, history_suite_name, subset_choices, suite_choices
from vocal_analyzer.benchmark_reader import baselines
from vocal_analyzer.benchmark_reader import compare as artifact_comparison
from vocal_analyzer.benchmark_reader.models import BenchmarkResultRow

BASELINE_REVIEW_ARTIFACTS: tuple[str, ...] = (
    "failures.json",
    "comparison.json",
    "validation-report.json",
    "validation-report.md",
)


class BaselineProvenanceError(ValueError):
    """Raised when run metadata cannot support a baseline blessing."""


def _normalized_result_payload(row: BenchmarkResultRow) -> BenchmarkResultRow:
    payload = cast(BenchmarkResultRow, json.loads(json.dumps(row)))
    payload["analysis_path"] = "<normalized>"
    result = payload.get("result")
    if not isinstance(result, dict):
        return payload
    result.setdefault("analysis_method_version", "1")
    result["timestamp"] = "<timestamp>"
    audio_info = result.get("audio_info")
    if isinstance(audio_info, dict):
        audio_info["file_path"] = "<audio-path>"
        # Strip the SNR estimate from exact-stability comparisons. The
        # min-statistics noise-floor estimator is sensitive to per-frame
        # quantization noise in the bottom-decile unvoiced pool and would
        # produce spurious row diffs across runs that are otherwise
        # byte-identical. The warning it drives is checked by the analyzer
        # unit tests, not the benchmark suite.
        audio_info.pop("estimated_snr_db", None)
    # Strip raw segment detail from stability comparisons while keeping the
    # aggregate per-vowel metrics that we explicitly benchmark. Also strip
    # the structured per-metric confidence records added by
    # ``build_metric_evidence`` and the per-vowel coverage evidence:
    # both are descriptive-only (they do not gate anything) and carry
    # fields like mean_stability that move with the segment selection
    # each run, so including them in exact comparisons would turn every
    # benchmark into a stability regression. Evidence stays in the stored
    # JSON for inspection; it just doesn't feed the CI compare.
    result.pop("metric_evidence", None)
    # Same treatment for F0 / spectral-tilt coherence (#101): a descriptive
    # correlation cue whose score moves with small voice-quality variations
    # across runs. Stays in the stored JSON for inspection.
    result.pop("f0_tilt_coherence", None)
    # Speaker similarity (#104) is explicitly capped at moderate confidence
    # and carries the descriptive_cue reason token. It is a per-user cue
    # against a user-enrolled reference; different developer machines may
    # have different (or no) enrollments, so keeping it in the exact-row
    # payload would turn benchmarks into an enrollment-presence test.
    result.pop("speaker_similarity", None)
    # Exact-row stability regresses the aggregate formant medians. Per-segment
    # timing and formant values add noise without adding regression coverage.
    formants = result.get("formants")
    if isinstance(formants, dict):
        formants.pop("vowel_segments", None)
        formants.pop("vowel_summaries", None)
        per_vowel = formants.get("per_vowel")
        if isinstance(per_vowel, dict):
            per_vowel.pop("vowel_segments", None)
            per_vowel.pop("vowel_summaries", None)
            per_vowel.pop("evidence", None)
    return payload


# Placeholders for developer-local provenance that must never reach a
# committed (and wheel-distributed) baseline bundle. Run-directory metadata
# legitimately captures the local artifact path and host name for debugging,
# but the blessed copy is redistributed, so those fields are scrubbed here.
ARTIFACT_DIR_PLACEHOLDER = "<artifact-dir>"
MACHINE_PLACEHOLDER = "<machine>"

# Matches an absolute path leading into a benchmark run directory, regardless
# of where the run was executed, so Markdown review artifacts can be relativized.
_ABSOLUTE_RUN_PATH = re.compile(r"/[^\s`\"]*?/(benchmarks/\.artifacts/runs/)")

# Matches the rendered "- Machine: <host>" line in Markdown review artifacts.
_MACHINE_LINE = re.compile(r"(?im)^(\s*-?\s*machine:\s*).+$")


def _scrub_run_metadata(meta: dict[str, object]) -> None:
    """Replace developer-local provenance (paths, host identifiers) in place."""
    if "artifact_dir" in meta:
        meta["artifact_dir"] = ARTIFACT_DIR_PLACEHOLDER
    environment = meta.get("environment")
    if isinstance(environment, dict) and "machine" in environment:
        # ``environment.machine`` carries ``platform.node()`` (the host name),
        # not the CPU architecture; the useful arch lives in ``environment.platform``.
        environment["machine"] = MACHINE_PLACEHOLDER


def _relative_run_dir(run_dir: str) -> str:
    path = Path(run_dir)
    if not path.is_absolute():
        return run_dir
    try:
        return path.relative_to(Path.cwd()).as_posix()
    except ValueError:
        parts = path.parts
        if "benchmarks" in parts:
            return Path(*parts[parts.index("benchmarks") :]).as_posix()
        return path.name


def _sanitized_review_artifact(payload: object) -> object:
    """Return a copy of a review artifact with local provenance scrubbed."""
    sanitized = json.loads(json.dumps(payload))
    if isinstance(sanitized, dict):
        run_dir = sanitized.get("run_dir")
        if isinstance(run_dir, str):
            sanitized["run_dir"] = _relative_run_dir(run_dir)
        run_metadata = sanitized.get("run_metadata")
        if isinstance(run_metadata, dict):
            _scrub_run_metadata(run_metadata)
    return sanitized


def _scrub_review_text(text: str, *, repo_root: Path) -> str:
    """Strip local paths and host identifiers from a Markdown review artifact."""
    text = text.replace(f"{repo_root}/", "")
    text = _ABSOLUTE_RUN_PATH.sub(r"\1", text)
    return _MACHINE_LINE.sub(rf"\g<1>{MACHINE_PLACEHOLDER}", text)


def _write_scrubbed_text(source: Path, destination: Path, *, repo_root: Path) -> None:
    destination.write_text(_scrub_review_text(source.read_text(), repo_root=repo_root))


def _sanitized_metadata_payload(payload: RunMetadata) -> RunMetadata:
    sanitized = cast(RunMetadata, json.loads(json.dumps(payload)))
    _scrub_run_metadata(cast("dict[str, object]", sanitized))
    return sanitized


def validate_blessing_metadata(
    metadata: Mapping[str, object],
    *,
    suite_name: str,
    allow_dirty_private_local: bool,
) -> None:
    """Require clean git provenance and production settings before blessing baselines."""
    if metadata.get("analysis_override") is not None:
        raise BaselineProvenanceError(
            "Cannot bless baseline: the run changed analysis settings in-process "
            f"({metadata['analysis_override']}). Bless only production runs."
        )
    git = metadata.get("git")
    if not isinstance(git, Mapping):
        raise BaselineProvenanceError(
            "Cannot bless baseline: run metadata is missing git provenance. "
            "Regenerate the run with benchmarks.run before blessing."
        )
    sha = git.get("sha")
    if not (
        isinstance(sha, str)
        and len(sha) == 40
        and all(char in "0123456789abcdefABCDEF" for char in sha)
    ):
        raise BaselineProvenanceError(
            "Cannot bless baseline: run metadata git.sha must be a full git SHA. "
            "Regenerate the run inside a git checkout before blessing."
        )
    short_sha = git.get("short_sha")
    if not (
        isinstance(short_sha, str)
        and 7 <= len(short_sha) <= 40
        and all(char in "0123456789abcdefABCDEF" for char in short_sha)
    ):
        raise BaselineProvenanceError(
            "Cannot bless baseline: run metadata git.short_sha must be a git SHA prefix. "
            "Regenerate the run inside a git checkout before blessing."
        )
    branch = git.get("branch")
    if not isinstance(branch, str) or not branch or branch == "no-git":
        raise BaselineProvenanceError(
            "Cannot bless baseline: run metadata git.branch must identify a git checkout. "
            "Regenerate the run inside a git checkout before blessing."
        )
    dirty = git.get("dirty")
    if not isinstance(dirty, bool):
        raise BaselineProvenanceError(
            "Cannot bless baseline: run metadata git.dirty must be a boolean. "
            "Regenerate the run with benchmarks.run before blessing."
        )
    if not dirty:
        return
    if suite_name == "private-local" and allow_dirty_private_local:
        return
    if suite_name == "private-local":
        raise BaselineProvenanceError(
            "Cannot bless dirty private-local baseline without the explicit "
            "--allow-dirty-private-local escape hatch. Use it only for local-only "
            "or private lanes that will not be committed."
        )
    raise BaselineProvenanceError(
        f"Cannot bless {suite_name!r} baseline from dirty run metadata. "
        "Commit or stash local changes, rerun the benchmark, then bless the clean run."
    )


def compare_exact_rows(
    first_rows: list[BenchmarkResultRow],
    second_rows: list[BenchmarkResultRow],
) -> list[ExactRowMismatch]:
    """Return exact-stability mismatches after stripping non-semantic fields."""
    mismatches: list[ExactRowMismatch] = []
    second_index = {row["entry_id"]: row for row in second_rows}
    first_entry_ids: set[object] = set()

    for first in first_rows:
        entry_id = first["entry_id"]
        first_entry_ids.add(entry_id)
        second = second_index.get(entry_id)
        if second is None:
            mismatches.append({"entry_id": entry_id, "reason": "missing_in_second_run"})
            continue
        if _normalized_result_payload(first) != _normalized_result_payload(second):
            mismatches.append({"entry_id": entry_id, "reason": "payload_mismatch"})

    for second in second_rows:
        entry_id = second["entry_id"]
        if entry_id not in first_entry_ids:
            mismatches.append({"entry_id": entry_id, "reason": "missing_in_first_run"})

    return mismatches


def exact_stability_check(
    suite_name: str = "public-seed",
    *,
    subset: str = "all",
    corridor: str = "off",
) -> StabilityResult:
    """Run one suite twice and compare normalized payloads."""
    # Validate before the first run: both runs take minutes, and a typo'd mode
    # should not cost two full suite executions before it is rejected.
    corridor_mode = baselines.as_corridor(corridor)
    first_run = run_suite(suite_name, subset=subset, corridor=corridor_mode)
    second_run = run_suite(suite_name, subset=subset, corridor=corridor_mode)
    first_rows = cast(list[BenchmarkResultRow], baselines.read_json(first_run / "results.json"))
    second_rows = cast(list[BenchmarkResultRow], baselines.read_json(second_run / "results.json"))
    mismatches = compare_exact_rows(first_rows, second_rows)
    return {
        "first_run": str(first_run),
        "second_run": str(second_run),
        "mismatches": mismatches,
        "passed": not mismatches,
        "suite": suite_name,
        "subset": subset,
        "corridor": corridor_mode,
    }


def bless_run(
    run_dir: Path,
    baseline_name: str,
    *,
    force: bool = False,
    suite_name: str | None = None,
    allow_dirty_private_local: bool = False,
) -> Path:
    """Copy one run into the suite-specific baseline directory."""
    resolved_suite = baselines.suite_from_run_dir(run_dir, suite_name)
    destination = baselines.baseline_dir(baseline_name, resolved_suite)
    if destination.exists() and not force:
        raise FileExistsError(
            f"Baseline '{baseline_name}' already exists at {destination}. "
            f"Pass force=True to overwrite."
        )
    if destination.exists():
        # Checked even under force. `--force` means "re-bless this leg's
        # baseline", never "convert a baseline to the other leg" — without this,
        # one command silently replaces a continuity baseline with corridor-on
        # numbers, and the loss is only noticed by the next corridor-off compare.
        run_corridor = baselines.corridor_from_metadata_dir(run_dir)
        destination_corridor = baselines.corridor_from_metadata_dir(destination)
        if run_corridor != destination_corridor:
            raise ValueError(
                f"Corridor mismatch: refusing to bless a corridor-{run_corridor} run over the "
                f"corridor-{destination_corridor} baseline {baseline_name!r}. Bless each leg "
                f"under its own baseline name (see benchmarks/baselines/registry.json)."
            )
    metadata = cast(RunMetadata, baselines.read_json(run_dir / "metadata.json"))
    validate_blessing_metadata(
        metadata,
        suite_name=resolved_suite,
        allow_dirty_private_local=allow_dirty_private_local,
    )
    destination.mkdir(parents=True, exist_ok=True)
    results = cast(list[BenchmarkResultRow], baselines.read_json(run_dir / "results.json"))

    write_json(destination / "metadata.json", _sanitized_metadata_payload(metadata))
    write_json(
        destination / "results.json",
        [_normalized_result_payload(row) for row in results],
    )
    repo_root = Path.cwd()
    _write_scrubbed_text(run_dir / "summary.md", destination / "summary.md", repo_root=repo_root)
    for artifact_name in BASELINE_REVIEW_ARTIFACTS:
        source = run_dir / artifact_name
        if not source.exists():
            continue
        if source.suffix == ".json":
            payload = _sanitized_review_artifact(baselines.read_json(source))
            write_json(destination / artifact_name, payload)
        else:
            _write_scrubbed_text(source, destination / artifact_name, repo_root=repo_root)
    return destination


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    stability = subparsers.add_parser(
        "stability", help="Run the exact same suite twice and compare outputs."
    )
    stability.add_argument(
        "--suite",
        choices=suite_choices(),
        default="public-seed",
        help="Benchmark suite to run twice.",
    )
    stability.add_argument(
        "--subset",
        choices=subset_choices(),
        default="all",
        help="Optional suite subset to run twice.",
    )
    stability.add_argument(
        "--corridor",
        choices=corridor_choices(),
        default="off",
        help="Formant ceiling-search mode to hold fixed across both runs.",
    )

    bless = subparsers.add_parser("bless", help="Copy one run into the suite baseline bundle.")
    bless.add_argument("run_dir", help="Path to a run artifact directory.")
    bless.add_argument("baseline_name", help="Name for the baseline bundle.")
    bless.add_argument(
        "--suite",
        choices=suite_choices(),
        default=None,
        help="Benchmark suite that owns the target baseline; infer from run metadata when omitted.",
    )
    bless.add_argument(
        "--force", action="store_true", help="Allow overwriting an existing baseline."
    )
    bless.add_argument(
        "--allow-dirty-private-local",
        action="store_true",
        help=(
            "Allow dirty git metadata only when blessing the private-local suite. "
            "Never use for committed public, sustained-vowel, pvqd-pilot, or "
            "gold-standard baselines."
        ),
    )

    compare = subparsers.add_parser("against-baseline", help="Compare a run against a baseline.")
    compare.add_argument("run_dir", help="Path to a run artifact directory.")
    compare.add_argument("baseline_name", help="Name of the blessed baseline bundle.")
    compare.add_argument(
        "--suite",
        choices=suite_choices(),
        default=None,
        help="Benchmark suite that owns the target baseline; infer from run metadata when omitted.",
    )
    compare.add_argument(
        "--subset",
        choices=subset_choices(),
        default="all",
        help="Subset semantics for comparing partial runs against full baselines.",
    )
    compare.add_argument(
        "--exit-nonzero-on-fail",
        action="store_true",
        help="Exit with status 1 when the comparison reports failures.",
    )

    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        if args.command == "stability":
            print(
                json.dumps(
                    exact_stability_check(
                        args.suite,
                        subset=args.subset,
                        corridor=args.corridor,
                    ),
                    indent=2,
                )
            )
            return

        if args.command == "bless":
            print(
                bless_run(
                    Path(args.run_dir),
                    args.baseline_name,
                    force=args.force,
                    suite_name=args.suite,
                    allow_dirty_private_local=args.allow_dirty_private_local,
                )
            )
            return

        if args.command == "against-baseline":
            result = artifact_comparison.compare_to_baseline(
                Path(args.run_dir),
                args.baseline_name,
                suite_name=args.suite,
                subset=getattr(args, "subset", "all"),
            )
            write_path = Path(args.run_dir) / "comparison.json"
            write_path.write_text(json.dumps(result, indent=2) + "\n")
            metadata = cast(RunMetadata, baselines.read_json(Path(args.run_dir) / "metadata.json"))
            append_history(
                build_history_record(
                    mode="compare",
                    timestamp=metadata["timestamp"],
                    suite=history_suite_name(
                        metadata["suite"],
                        metadata.get("subset", "all"),
                        corridor=metadata.get("corridor", "off"),
                    ),
                    baseline_version=result["baseline_name"],
                    git=metadata["git"],
                    environment=metadata["environment"],
                    pass_count=result["total_files"]
                    - len(
                        {
                            f["entry_id"]
                            for f in result["failures"]
                            if f["kind"] not in ("relation", "relation_skipped")
                        }
                    ),
                    warn_count=result["summary"]["warning_count"],
                    fail_count=result["summary"]["failure_count"],
                    artifact_dir=str(Path(args.run_dir)),
                )
            )
            print(json.dumps(result, indent=2))
            if getattr(args, "exit_nonzero_on_fail", False) and not result["passed"]:
                raise SystemExit(1)
            return

        raise ValueError(f"Unsupported command: {args.command}")
    except (FileNotFoundError, FileExistsError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
