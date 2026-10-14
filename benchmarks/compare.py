"""Baseline and stability helpers for benchmark runs."""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections import defaultdict
from collections.abc import Mapping
from math import isfinite
from pathlib import Path
from typing import Literal, cast

from benchmarks.history import append_history, build_history_record
from benchmarks.metric_lookup import flatten_numeric_metrics, numeric_metric
from benchmarks.models import (
    BenchmarkFailureRow,
    BenchmarkResultRow,
    ComparisonFinding,
    ComparisonResult,
    ComparisonSummary,
    ExactRowMismatch,
    RelationFinding,
    RelationSkippedFinding,
    RunMetadata,
    StabilityResult,
    classification_flip_finding,
    comparator_delta_finding,
    comparator_skipped_finding,
    expected_warning_missing_finding,
    gold_standard_deviation_finding,
    metric_delta_finding,
    missing_baseline_finding,
    missing_in_run_finding,
    missing_metric_finding,
    new_classification_finding,
    relation_finding,
    relation_skipped_finding,
    run_failure_finding,
    unexpected_warning_fired_finding,
)
from benchmarks.reporting import write_json
from benchmarks.run import run_suite
from benchmarks.suites import (
    CorridorMode,
    as_corridor,
    baseline_root,
    corridor_choices,
    history_suite_name,
    subset_choices,
    suite_choices,
    suite_metric_tolerances,
)
from benchmarks.tolerances import BASELINE_METRIC_EXEMPTIONS, METRIC_TOLERANCES
from vocal_analyzer.engine.method_versions import method_version

logger = logging.getLogger(__name__)
BASELINE_REVIEW_ARTIFACTS: tuple[str, ...] = (
    "failures.json",
    "comparison.json",
    "validation-report.json",
    "validation-report.md",
)


class BaselineProvenanceError(ValueError):
    """Raised when run metadata cannot support a baseline blessing."""


def _read_json(path: Path) -> object:
    return json.loads(path.read_text())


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
    # ``_build_metric_evidence`` and the per-vowel coverage evidence:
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
    # PVQD voice-quality perception is a derived model prediction. The model
    # artifact is gated by its own held-out validation report; exact acoustic
    # row stability should not fail just because a legacy baseline predates
    # the perception field or because a model artifact is installed locally.
    result.pop("voice_quality_perception", None)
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
    corridor_mode = as_corridor(corridor)
    first_run = run_suite(suite_name, subset=subset, corridor=corridor_mode)
    second_run = run_suite(suite_name, subset=subset, corridor=corridor_mode)
    first_rows = cast(list[BenchmarkResultRow], _read_json(first_run / "results.json"))
    second_rows = cast(list[BenchmarkResultRow], _read_json(second_run / "results.json"))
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


def _suite_from_run_dir(run_dir: Path, suite_name: str | None) -> str:
    metadata_path = run_dir / "metadata.json"
    if suite_name is not None:
        if metadata_path.exists():
            metadata = cast(object, _read_json(metadata_path))
            if not isinstance(metadata, dict):
                raise ValueError(f"Run metadata at {metadata_path} must contain a JSON object.")
            metadata_suite = metadata.get("suite")
            if not isinstance(metadata_suite, str) or not metadata_suite:
                raise ValueError(
                    f"Run metadata at {metadata_path} is missing a valid string 'suite' field."
                )
            if metadata_suite != suite_name:
                raise ValueError(
                    f"Explicit suite {suite_name!r} does not match run metadata "
                    f"suite {metadata_suite!r} at {metadata_path}."
                )
        return suite_name
    if not metadata_path.exists():
        logger.warning(
            "No metadata.json found at %s; falling back to suite 'public-seed'.",
            metadata_path,
        )
        return "public-seed"

    metadata = cast(object, _read_json(metadata_path))
    if not isinstance(metadata, dict):
        raise ValueError(f"Run metadata at {metadata_path} must contain a JSON object.")
    suite = metadata.get("suite")
    if not isinstance(suite, str) or not suite:
        raise ValueError(
            f"Run metadata at {metadata_path} is missing a valid string 'suite' field."
        )
    return suite


def corridor_from_metadata_dir(bundle_dir: Path) -> CorridorMode:
    """Read the corridor mode recorded by a run or baseline bundle.

    Two distinct cases both read as "off", for different reasons:

    * **No `corridor` field.** The benchmark runner pinned the ceiling search off
      in `7dbf156`; every bundle blessed from that commit onward — including all
      four currently registry-pinned baselines — was produced corridor-off.
      Bundles blessed *before* it inherited the production default and were
      really corridor-**on**: `public-seed-v1`/`v2`/`v3` and
      `sustained-vowel-v1`/`v2`/`v3`. Those six are unpinned historical artifacts
      that nothing compares against, and they are indistinguishable here without
      git archaeology, so they are documented rather than detected — do not use
      them as corridor-off comparison targets.
    * **No `metadata.json` at all.** `run_suite` writes metadata inside the
      staging dir before the atomic publish, so a run bundle without one cannot
      come from this harness; the tolerance exists for hand-assembled fixtures.
      Note this makes the fallback symmetric: if the field were ever dropped from
      *both* sides, the corridor guard would degrade to a no-op silently.
    """
    metadata_path = bundle_dir / "metadata.json"
    if not metadata_path.exists():
        return "off"
    metadata = cast(object, _read_json(metadata_path))
    if not isinstance(metadata, dict):
        raise ValueError(f"Metadata at {metadata_path} must contain a JSON object.")
    corridor = metadata.get("corridor", "off")
    if not isinstance(corridor, str):
        raise ValueError(f"Metadata at {metadata_path} has a non-string 'corridor' field.")
    return as_corridor(corridor)


def _assert_matching_corridor(run_dir: Path, baseline: Path, baseline_name: str) -> None:
    """Refuse to score a run against a baseline from the other corridor leg.

    Corridor-on and corridor-off produce genuinely different formant numbers, so
    a cross-leg comparison is either a spurious regression or — worse — a silent
    pass that hides one. Each leg compares only against its own blessed baseline.
    """
    run_corridor = corridor_from_metadata_dir(run_dir)
    baseline_corridor = corridor_from_metadata_dir(baseline)
    if run_corridor != baseline_corridor:
        raise ValueError(
            f"Corridor mismatch: run {run_dir} is corridor-{run_corridor} but baseline "
            f"{baseline_name!r} is corridor-{baseline_corridor}. Compare each leg against "
            f"its own blessed baseline (see benchmarks/baselines/registry.json)."
        )


def baseline_dir(name: str, suite_name: str = "public-seed") -> Path:
    """Return the baseline path for one named suite."""
    return baseline_root(suite_name) / name


def bless_run(
    run_dir: Path,
    baseline_name: str,
    *,
    force: bool = False,
    suite_name: str | None = None,
    allow_dirty_private_local: bool = False,
) -> Path:
    """Copy one run into the suite-specific baseline directory."""
    resolved_suite = _suite_from_run_dir(run_dir, suite_name)
    destination = baseline_dir(baseline_name, resolved_suite)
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
        run_corridor = corridor_from_metadata_dir(run_dir)
        destination_corridor = corridor_from_metadata_dir(destination)
        if run_corridor != destination_corridor:
            raise ValueError(
                f"Corridor mismatch: refusing to bless a corridor-{run_corridor} run over the "
                f"corridor-{destination_corridor} baseline {baseline_name!r}. Bless each leg "
                f"under its own baseline name (see benchmarks/baselines/registry.json)."
            )
    metadata = cast(RunMetadata, _read_json(run_dir / "metadata.json"))
    validate_blessing_metadata(
        metadata,
        suite_name=resolved_suite,
        allow_dirty_private_local=allow_dirty_private_local,
    )
    destination.mkdir(parents=True, exist_ok=True)
    results = cast(list[BenchmarkResultRow], _read_json(run_dir / "results.json"))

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
            write_json(destination / artifact_name, _sanitized_review_artifact(_read_json(source)))
        else:
            _write_scrubbed_text(source, destination / artifact_name, repo_root=repo_root)
    return destination


def _get_metric(row: BenchmarkResultRow, path: str) -> float:
    metric = numeric_metric(row.get("result"), path)
    if metric is None:
        entry_id = row.get("entry_id", "<unknown-entry>")
        raise ValueError(f"Metric lookup failed for entry '{entry_id}' at '{path}'")
    return metric


def _has_metric(row: BenchmarkResultRow, path: str) -> bool:
    return numeric_metric(row.get("result"), path) is not None


def comparison_tolerances(suite_name: str) -> Mapping[str, object]:
    """Resolve suite-specific criteria shared by comparisons and validation reports."""
    tolerances = METRIC_TOLERANCES | dict(suite_metric_tolerances(suite_name))
    if suite_name == "klattwerk-anchors":
        tolerances.pop("formants.f4_median")
    return tolerances


def _allowed_delta(tolerance: object, expected: float) -> float:
    allowed_delta = getattr(tolerance, "allowed_delta", None)
    if not callable(allowed_delta):
        raise ValueError(f"Invalid metric tolerance for expected value {expected!r}")
    return float(allowed_delta(expected))




def _collect_metric_evidence_reasons(row: BenchmarkResultRow) -> set[str]:
    """Return the union of reason codes across every metric_evidence entry.

    Read from ``row["result"]``, not the normalized payload:
    ``_normalized_result_payload`` strips ``metric_evidence``.
    Missing or malformed entries contribute no reasons.
    """
    result = row.get("result")
    if not isinstance(result, Mapping):
        return set()
    evidence = result.get("metric_evidence")
    if not isinstance(evidence, Mapping):
        return set()
    reasons: set[str] = set()
    for entry in evidence.values():
        if not isinstance(entry, Mapping):
            continue
        raw_reasons = entry.get("reasons")
        if not isinstance(raw_reasons, list):
            continue
        reasons.update(r for r in raw_reasons if isinstance(r, str) and r)
    return reasons


def _expected_warning_findings(row: BenchmarkResultRow) -> list[ComparisonFinding]:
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


def _comparator_delta_findings(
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
        if not _has_metric(row, metric_path_raw):
            continue
        tolerance = tolerances.get(metric_path_raw)
        if tolerance is None:
            continue
        actual = _get_metric(row, metric_path_raw)
        expected = float(reported)
        delta = abs(actual - expected)
        allowed = _allowed_delta(tolerance, expected)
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


def _reference_pitch_findings(row: BenchmarkResultRow) -> list[ComparisonFinding]:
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


def _anchor_flip_severity(row: BenchmarkResultRow) -> str:
    tags = set(row["metadata"].get("tags", []))
    return "fail" if "baseline" in tags or "neutral" in tags else "warn"


def _pitch_variability_metric(row: BenchmarkResultRow) -> tuple[str, float]:
    """Use semitone variability when available, with Hz SD as legacy fallback."""
    if _has_metric(row, "pitch.std_dev_semitones"):
        return "semitones", _get_metric(row, "pitch.std_dev_semitones")
    return "Hz", _get_metric(row, "pitch.std_dev")


def _pitch_variability_relation_finding(
    *,
    group: str,
    neutral: BenchmarkResultRow,
    comparison: BenchmarkResultRow,
    comparison_label: str,
    severity: Literal["fail", "warn"],
    message: str,
) -> RelationFinding | RelationSkippedFinding | None:
    comparison_unit, comparison_value = _pitch_variability_metric(comparison)
    neutral_unit, neutral_value = _pitch_variability_metric(neutral)
    if comparison_unit != neutral_unit:
        logger.warning(
            "Skipping %s pitch variability relation in %s because entries use "
            "mixed units (%s vs %s)",
            comparison_label,
            group,
            comparison_unit,
            neutral_unit,
        )
        return relation_skipped_finding(
            severity="warn",
            group=group,
            message=(
                "skipped "
                f"{comparison_label} vs neutral pitch variability check because entries use "
                f"mixed units ({comparison_unit} vs {neutral_unit})"
            ),
        )
    if comparison_value <= neutral_value:
        return relation_finding(severity=severity, group=group, message=message)
    return None


def _metric_relation_finding(
    *,
    group: str,
    higher: BenchmarkResultRow,
    lower: BenchmarkResultRow,
    metric_path: str,
    message: str,
    severity: Literal["fail", "warn"],
) -> RelationFinding | RelationSkippedFinding | None:
    if not _has_metric(higher, metric_path) or not _has_metric(lower, metric_path):
        return relation_skipped_finding(
            severity="warn",
            group=group,
            message=f"skipped {metric_path} relation because a metric is unavailable",
        )
    if _get_metric(higher, metric_path) <= _get_metric(lower, metric_path):
        return relation_finding(severity=severity, group=group, message=message)
    return None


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
        if not _has_metric(row, metric_path):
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
        actual = _get_metric(row, metric_path)
        delta = abs(actual - expected)
        allowed = _allowed_delta(tolerance, expected)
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


def compare_to_baseline(
    run_dir: Path,
    baseline_name: str,
    *,
    suite_name: str | None = None,
    subset: str = "all",
) -> ComparisonResult:
    """Compare one run bundle against a blessed baseline."""
    resolved_suite = _suite_from_run_dir(run_dir, suite_name)
    baseline = baseline_dir(baseline_name, resolved_suite)
    current_rows = cast(list[BenchmarkResultRow], _read_json(run_dir / "results.json"))
    run_failures_path = run_dir / "failures.json"
    run_failures = (
        cast(list[BenchmarkFailureRow], _read_json(run_failures_path))
        if run_failures_path.exists()
        else []
    )
    baseline_rows = cast(list[BenchmarkResultRow], _read_json(baseline / "results.json"))
    if not baseline_rows:
        raise ValueError(
            f"Baseline '{baseline_name}' has no result rows — "
            f"cannot compare against an empty baseline."
        )
    # Deliberately after the baseline read: a nonexistent or empty baseline must
    # report itself as missing rather than as "corridor-off", which is what an
    # absent metadata.json would otherwise make it look like. Still ahead of all
    # tolerance work, so a genuine cross-leg comparison costs nothing.
    _assert_matching_corridor(run_dir, baseline, baseline_name)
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
        for finding in _expected_warning_findings(row):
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
            if _has_metric(baseline_row, metric_path)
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
            if not _has_metric(baseline_row, metric_path):
                continue
            if not _has_metric(row, metric_path):
                metric_findings.append(
                    missing_metric_finding(
                        entry_id=row["entry_id"],
                        metric=metric_path,
                    )
                )
                continue
            if metric_path in exempt_metrics:
                continue
            expected = _get_metric(baseline_row, metric_path)
            actual = _get_metric(row, metric_path)
            delta = abs(actual - expected)
            allowed = _allowed_delta(tolerance, expected)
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
        for finding in _comparator_delta_findings(row, comparator_metadata, tolerances):
            if finding["kind"] == "comparator_skipped":
                info.append(finding)
            else:
                warnings.append(finding)

        failures.extend(_reference_pitch_findings(row))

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


def relation_checks(
    rows: list[BenchmarkResultRow],
) -> list[RelationFinding | RelationSkippedFinding]:
    """Evaluate grouped directional checks on one benchmark run."""
    grouped: dict[str, dict[str, list[BenchmarkResultRow]]] = defaultdict(lambda: defaultdict(list))
    for row in rows:
        relation_group = row["metadata"].get("relation_group")
        relation_role = row["metadata"].get("relation_role")
        if relation_group and relation_role:
            grouped[relation_group][relation_role].append(row)

    findings: list[RelationFinding | RelationSkippedFinding] = []
    for group, items in grouped.items():
        if group.startswith("ravdess-"):
            neutral_list = items.get("neutral", [])
            neutral = neutral_list[0] if neutral_list else None
            happy_list = items.get("happy_high", []) or items.get("happy_low", [])
            happy_high = happy_list[0] if happy_list else None
            angry_list = items.get("angry_high", [])
            angry_high = angry_list[0] if angry_list else None
            if neutral and happy_high:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=happy_high,
                    comparison_label="happy_high",
                    severity="fail",
                    message="happy delivery should increase pitch variability over neutral",
                )
                if finding is not None:
                    findings.append(finding)
            if neutral and angry_high:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=angry_high,
                    comparison_label="angry_high",
                    severity="warn",
                    message="high-intensity angry delivery should increase pitch variability",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("emov-"):
            neutral_list = items.get("neutral", [])
            neutral = neutral_list[0] if neutral_list else None
            amused_list = items.get("amused", [])
            amused = amused_list[0] if amused_list else None
            anger_list = items.get("anger", [])
            anger = anger_list[0] if anger_list else None
            if neutral and amused:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=amused,
                    comparison_label="amused",
                    severity="warn",
                    message="amused delivery should usually raise pitch variability above neutral",
                )
                if finding is not None:
                    findings.append(finding)
            if neutral and anger:
                finding = _pitch_variability_relation_finding(
                    group=group,
                    neutral=neutral,
                    comparison=anger,
                    comparison_label="anger",
                    severity="warn",
                    message="anger should usually raise pitch variability above neutral",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("synthetic-vq-"):
            duplicate_roles = [
                role for role in ("clean", "breathy", "rough") if len(items.get(role, [])) > 1
            ]
            if duplicate_roles:
                findings.append(
                    relation_skipped_finding(
                        severity="warn",
                        group=group,
                        message=(
                            "skipped synthetic voice-quality relation because duplicate "
                            f"role rows were present: {', '.join(sorted(duplicate_roles))}"
                        ),
                    )
                )
                continue
            clean = items.get("clean", [None])[0]
            breathy = items.get("breathy", [None])[0]
            rough = items.get("rough", [None])[0]
            for comparison, label in ((breathy, "breathy"), (rough, "rough")):
                if clean is None or comparison is None:
                    continue
                for metric_path in (
                    "voice_quality.cpps_db",
                    "harmonicity.mean_hnr_db",
                ):
                    finding = _metric_relation_finding(
                        group=group,
                        higher=clean,
                        lower=comparison,
                        metric_path=metric_path,
                        severity="fail",
                        message=(
                            f"clean synthetic vowel should keep {metric_path} above "
                            f"{label} seeded-noise variant"
                        ),
                    )
                    if finding is not None:
                        findings.append(finding)
            if breathy is not None and rough is not None:
                finding = _metric_relation_finding(
                    group=group,
                    higher=breathy,
                    lower=rough,
                    metric_path="voice_quality.cpps_db",
                    severity="warn",
                    message="breathy synthetic vowel should keep CPPS above rough variant",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("cmu-"):
            all_rows = [row for role_rows in items.values() for row in role_rows]
            medians = [_get_metric(row, "pitch.median") for row in all_rows]
            if medians and max(medians) - min(medians) > 35.0:
                findings.append(
                    relation_finding(
                        severity="warn",
                        group=group,
                        message="same-speaker neutral prompts drifted more than expected",
                    )
                )
        elif group == "thorsten-neutral-length":
            all_rows = [row for role_rows in items.values() for row in role_rows]
            pitch_classes = {row["classifications"]["pitch"] for row in all_rows}
            if len(pitch_classes) > 1:
                findings.append(
                    relation_finding(
                        severity="warn",
                        group=group,
                        message=(
                            "Thorsten neutral clips changed pitch classification across lengths"
                        ),
                    )
                )
        elif group.startswith("klattwerk-"):
            for higher_role, lower_role, metric in (
                ("i", "u", "formants.f2_median"),
                ("a", "i", "formants.f1_median"),
                ("a", "u", "formants.f1_median"),
            ):
                if higher_role not in items or lower_role not in items:
                    continue
                higher, lower = items[higher_role][0], items[lower_role][0]
                stress = any(is_stress_reference(row) for row in (higher, lower))
                finding = _metric_relation_finding(
                    higher=higher,
                    lower=lower,
                    metric_path=metric,
                    group=group,
                    message=f"/{higher_role}/ should keep higher {metric} than /{lower_role}/",
                    severity="warn" if stress else "fail",
                )
                if finding is not None:
                    findings.append(finding)
        elif group.startswith("sustained-vowel-"):
            a_row = items.get("a", [None])[0]
            e_row = items.get("e", [None])[0]
            i_row = items.get("i", [None])[0]
            o_row = items.get("o", [None])[0]
            u_row = items.get("u", [None])[0]
            if (
                a_row
                and i_row
                and (
                    _get_metric(a_row, "formants.f1_median")
                    <= _get_metric(i_row, "formants.f1_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="sustained /a/ should keep a higher F1 than sustained /i/",
                    )
                )
            if (
                a_row
                and u_row
                and (
                    _get_metric(a_row, "formants.f1_median")
                    <= _get_metric(u_row, "formants.f1_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="sustained /a/ should keep a higher F1 than sustained /u/",
                    )
                )
            if (
                i_row
                and o_row
                and (
                    _get_metric(i_row, "formants.f2_median")
                    <= _get_metric(o_row, "formants.f2_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="front vowel /i/ should keep a higher F2 than back vowel /o/",
                    )
                )
            if (
                e_row
                and u_row
                and (
                    _get_metric(e_row, "formants.f2_median")
                    <= _get_metric(u_row, "formants.f2_median")
                )
            ):
                findings.append(
                    relation_finding(
                        severity="fail",
                        group=group,
                        message="front vowel /e/ should keep a higher F2 than back vowel /u/",
                    )
                )

    return findings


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
            result = compare_to_baseline(
                Path(args.run_dir),
                args.baseline_name,
                suite_name=args.suite,
                subset=getattr(args, "subset", "all"),
            )
            write_path = Path(args.run_dir) / "comparison.json"
            write_path.write_text(json.dumps(result, indent=2) + "\n")
            metadata = cast(RunMetadata, _read_json(Path(args.run_dir) / "metadata.json"))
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
