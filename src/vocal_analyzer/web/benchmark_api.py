"""Read-only API routes for the benchmark dashboard."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

import vocal_analyzer.benchmark_reader.history as bench_history
from vocal_analyzer.benchmark_reader import perf_history
from vocal_analyzer.benchmark_reader.baselines import baseline_dir, latest_blessed_baseline
from vocal_analyzer.benchmark_reader.compare import compare_to_baseline
from vocal_analyzer.benchmark_reader.metric_lookup import MISSING_VALUE_POLICY, numeric_metric
from vocal_analyzer.benchmark_reader.paths import RUNS_DIR
from vocal_analyzer.benchmark_reader.perf_paths import PERF_RUNS_DIR
from vocal_analyzer.benchmark_reader.tolerances import (
    BASELINE_METRIC_EXEMPTIONS,
    METRIC_TOLERANCES,
    allowed_delta,
    comparison_tolerances,
    suite_metric_tolerances,
)
from vocal_analyzer.web.errors import (
    CODE_BENCHMARK_HISTORY_UNREADABLE,
    CODE_BENCHMARK_RUN_CORRUPT,
    CODE_RUN_NOT_FOUND,
    CODE_UNKNOWN_METRIC,
    CODE_VALIDATION_FAILED,
    ApiError,
    ApiErrorEnvelope,
    RaisedApiError,
)

logger = logging.getLogger(__name__)

benchmark_router = APIRouter()

# Intentionally outside the typed response models: benchmark payloads contain dynamic history rows
# whose shape follows the selected suite and stored artifact version.

_RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{7}$")
_CORRUPT = object()  # sentinel distinct from None (missing) — compared with `is`


def _extract_run_id(artifact_dir: str) -> str | None:
    """Extract run_id from an artifact_dir path (last component)."""
    name = Path(artifact_dir).name
    if _RUN_ID_RE.match(name):
        return name
    return None


def _normalize_suite(suite: str) -> str:
    """Normalize suite names (e.g. public_seed -> public-seed)."""
    return suite.replace("_", "-")


def _read_run_json(run_id: str, filename: str, *, base: Path | None = None) -> Any:
    """Read a JSON file from a run directory with path-traversal guard."""
    if base is None:
        base = RUNS_DIR
    if not _RUN_ID_RE.match(run_id):
        return None
    target = (base / run_id / filename).resolve()
    if not target.is_relative_to(base.resolve()):
        return None
    if not target.exists():
        return None
    try:
        return json.loads(target.read_text())
    except (json.JSONDecodeError, OSError, UnicodeDecodeError):
        logger.exception("Failed to read %s for run %s", filename, run_id)
        return _CORRUPT


def _require_valid_run_id(
    run_id: str,
    *,
    message: str = "Invalid run_id format",
    details: dict[str, Any] | None = None,
) -> None:
    """Reject run ids that don't match the artifact-directory format."""
    if not _RUN_ID_RE.match(run_id):
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message=message,
                status=422,
                details=details,
            )
        )


def _load_run_artifact_or_raise(
    run_id: str,
    filename: str,
    *,
    base: Path | None = None,
    corrupt_message: str,
    not_found_message: str | None = None,
    details: dict[str, Any] | None = None,
) -> Any:
    """Read a run artifact, mapping corrupt → 500 and (optionally) missing → 404.

    ``details`` rides along on both envelopes (the corrupt one also names
    the artifact). Pass ``not_found_message=None`` for artifacts whose
    absence is handled by the caller instead of being a 404.
    """
    data = _read_run_json(run_id, filename, base=base)
    if data is _CORRUPT:
        raise RaisedApiError(
            ApiError(
                code=CODE_BENCHMARK_RUN_CORRUPT,
                message=corrupt_message,
                status=500,
                details={**(details or {}), "artifact": filename},
            )
        )
    if data is None and not_found_message is not None:
        raise RaisedApiError(
            ApiError(
                code=CODE_RUN_NOT_FOUND,
                message=not_found_message,
                status=404,
                details=details,
            )
        )
    return data


def _get_metric_value(result: dict[str, Any], path: str) -> float | None:
    return numeric_metric(result, path)


def _flatten_metrics(result: dict[str, Any]) -> dict[str, float | None]:
    """Flatten a nested result dict into dot-path metric keys."""
    return {key: _get_metric_value(result, key) for key in METRIC_TOLERANCES}


@benchmark_router.get("/history")
def get_history(
    suite: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    """Return regression benchmark history."""
    try:
        records = bench_history.read_history()
    except (OSError, ValueError) as exc:
        logger.exception("Failed to read benchmark history")
        raise RaisedApiError(
            ApiError(
                code=CODE_BENCHMARK_HISTORY_UNREADABLE,
                message="Failed to read benchmark history",
                status=500,
            ),
        ) from exc

    normalized: list[dict[str, Any]] = []
    for row in records:
        entry: dict[str, Any] = dict(row)
        entry["suite"] = _normalize_suite(str(entry.get("suite", "")))
        entry["run_id"] = _extract_run_id(str(entry.get("artifact_dir", "")))
        entry.pop("artifact_dir", None)
        normalized.append(entry)

    if suite:
        target = _normalize_suite(suite)
        normalized = [r for r in normalized if r.get("suite") == target]

    total = len(normalized)
    records_out = normalized[-limit:]

    return JSONResponse({"records": records_out, "total": total})


@benchmark_router.get("/perf/history")
def get_perf_history(
    limit: int = Query(50, ge=1, le=200),
) -> JSONResponse:
    """Return performance benchmark history."""
    try:
        records = perf_history.read_history()
    except (OSError, ValueError) as exc:
        logger.exception("Failed to read performance history")
        raise RaisedApiError(
            ApiError(
                code=CODE_BENCHMARK_HISTORY_UNREADABLE,
                message="Failed to read performance history",
                status=500,
            ),
        ) from exc

    normalized: list[dict[str, Any]] = []
    for row in records:
        entry = dict(row)
        entry["run_id"] = _extract_run_id(str(entry.get("artifact_dir", "")))
        entry.pop("artifact_dir", None)
        normalized.append(entry)

    total = len(normalized)
    records_out = normalized[-limit:]

    return JSONResponse({"records": records_out, "total": total})


@benchmark_router.get("/runs/{run_id}", responses={404: {"model": ApiErrorEnvelope}})
def get_run_detail(run_id: str) -> JSONResponse:
    """Return metadata and summary for a single benchmark run."""
    _require_valid_run_id(run_id)
    metadata = _load_run_artifact_or_raise(
        run_id,
        "metadata.json",
        corrupt_message="Corrupt metadata for run",
        not_found_message="Run not found",
    )

    corrupt_artifacts: list[str] = []

    results = _read_run_json(run_id, "results.json")
    if results is _CORRUPT:
        corrupt_artifacts.append("results.json")
    result_count = len(results) if isinstance(results, list) else 0

    failures = _read_run_json(run_id, "failures.json")
    if failures is _CORRUPT:
        corrupt_artifacts.append("failures.json")
    failure_count = len(failures) if isinstance(failures, list) else 0

    comparison_raw = _read_run_json(run_id, "comparison.json")
    if comparison_raw is _CORRUPT:
        corrupt_artifacts.append("comparison.json")
    comparison = None
    if isinstance(comparison_raw, dict) and comparison_raw.get("status") != "not_run":
        comparison = comparison_raw

    response: dict[str, Any] = {
        "run_id": run_id,
        "metadata": metadata,
        "result_count": result_count,
        "failure_count": failure_count,
        "comparison": comparison,
    }
    if corrupt_artifacts:
        response["corrupt_artifacts"] = corrupt_artifacts
    return JSONResponse(response)


_KEY_METRICS = [
    "pitch.median",
    "pitch.mean",
    "pitch.std_dev",
    "formants.f1_median",
    "formants.f2_median",
    "formants.formant_dispersion_hz",
    "formants.vtl_cm",
    "harmonicity.mean_hnr_db",
    "voice_quality.cpps_db",
    "voice_quality.jitter_local_percent",
    "voice_quality.shimmer_local_percent",
]


@benchmark_router.get("/runs/{run_id}/results", responses={404: {"model": ApiErrorEnvelope}})
def get_run_results(
    run_id: str,
    entry_id: str | None = Query(None),
) -> JSONResponse:
    """Return per-file result rows for a single run."""
    _require_valid_run_id(run_id)
    results = _load_run_artifact_or_raise(
        run_id,
        "results.json",
        corrupt_message="Corrupt results.json",
        not_found_message="Run not found",
    )

    if not isinstance(results, list):
        raise RaisedApiError(
            ApiError(
                code=CODE_BENCHMARK_RUN_CORRUPT,
                message="Malformed results",
                status=500,
                details={"artifact": "results.json"},
            ),
        )

    failures_raw = _read_run_json(run_id, "failures.json")
    failures_corrupt = failures_raw is _CORRUPT
    failures = failures_raw if isinstance(failures_raw, list) else []

    metadata = _read_run_json(run_id, "metadata.json")
    suite = ""
    if isinstance(metadata, dict):
        suite = str(metadata.get("suite", ""))
    baseline_name = None
    baseline_index = None
    comparison = None
    tolerance_provenance: dict[str, str] = {}
    tolerances: Mapping[str, object] = {}
    if suite:
        suite = _normalize_suite(suite)
        corridor = metadata.get("corridor", "off")
        baseline_name = latest_blessed_baseline(suite, corridor=corridor)
        overrides = suite_metric_tolerances(suite)
        tolerances = comparison_tolerances(suite)
        tolerance_provenance = {
            key: "manifest override" if key in overrides else "global" for key in tolerances
        }
        # compare_to_baseline reads failures.json itself, so an unparseable one
        # would abort the whole response; report it and serve the rest instead.
        if baseline_name and not failures_corrupt:
            try:
                comparison = compare_to_baseline(
                    RUNS_DIR / run_id,
                    baseline_name,
                    suite_name=suite,
                    subset=metadata.get("subset", "all"),
                )
                baseline_rows = json.loads(
                    (baseline_dir(baseline_name, suite) / "results.json").read_text()
                )
                baseline_index = {row["entry_id"]: row for row in baseline_rows}
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise RaisedApiError(
                    ApiError(
                        code=CODE_BENCHMARK_RUN_CORRUPT,
                        message="Benchmark comparison could not be evaluated",
                        status=500,
                        details={"baseline_id": baseline_name},
                    )
                ) from exc

    metric_statuses = {}
    if comparison:
        for finding in comparison["warnings"]:
            metric_statuses[finding.get("entry_id"), finding.get("metric")] = "warn"
        for finding in comparison["failures"]:
            metric_statuses[finding.get("entry_id"), finding.get("metric")] = "fail"

    rows = []
    for row in results:
        eid = row.get("entry_id", "")
        if entry_id and eid != entry_id:
            continue
        metrics = _flatten_metrics(row.get("result", {}))

        metric_details: dict[str, Any] = {}
        baseline_row = baseline_index.get(eid) if baseline_index else None
        for key in _KEY_METRICS:
            actual = metrics.get(key)
            expected = None
            if baseline_row:
                expected = _get_metric_value(baseline_row.get("result", {}), key)
            checked = (
                expected is not None
                and key in tolerances
                and comparison is not None
                and key not in BASELINE_METRIC_EXEMPTIONS.get(eid, frozenset())
            )
            status = metric_statuses.get((eid, key), "pass" if checked else "unknown")
            metric_details[key] = {
                "value": actual,
                "status": status,
                "expected": expected,
                "delta": abs(actual - expected)
                if actual is not None and expected is not None
                else None,
                "allowed": allowed_delta(tolerances[key], expected)
                if checked and expected is not None
                else None,
            }

        rows.append(
            {
                "entry_id": eid,
                "dataset": row.get("dataset"),
                "bucket": row.get("bucket"),
                "speaker_id": row.get("speaker_id"),
                "status": (
                    "fail"
                    if comparison
                    and any(finding.get("entry_id") == eid for finding in comparison["failures"])
                    else "pass"
                    if comparison
                    else "unknown"
                ),
                "classifications": row.get("classifications", {}),
                "summary": row.get("summary", ""),
                "metrics": metrics,
                "metric_details": metric_details,
            }
        )

    response: dict[str, Any] = {
        "run_id": run_id,
        "results": rows,
        "failures": failures,
        "has_baseline": baseline_index is not None,
        "baseline_id": baseline_name,
        "comparison": comparison,
        "tolerance_provenance": tolerance_provenance,
        "missing_value_policy": MISSING_VALUE_POLICY,
    }
    if failures_corrupt:
        response["failures_corrupt"] = True
    return JSONResponse(response)


@benchmark_router.get("/compare", responses={404: {"model": ApiErrorEnvelope}})
def get_compare(
    metric: str = Query(...),
    run_ids: str = Query(...),
    entry_id: str | None = Query(None),
) -> JSONResponse:
    """Compare a metric across multiple runs for drill-down charts."""
    if metric not in METRIC_TOLERANCES:
        raise RaisedApiError(
            ApiError(
                code=CODE_UNKNOWN_METRIC,
                message=f"Unknown metric: {metric}",
                status=422,
                details={"metric": metric},
            ),
        )

    ids = [r.strip() for r in run_ids.split(",") if r.strip()]
    if len(ids) > 10:
        raise RaisedApiError(
            ApiError(
                code=CODE_VALIDATION_FAILED,
                message="Maximum 10 runs per comparison",
                status=422,
            ),
        )
    for rid in ids:
        _require_valid_run_id(
            rid,
            message=f"Invalid run_id format: {rid}",
            details={"run_id": rid},
        )

    runs_meta: list[dict[str, Any]] = []
    all_entries: dict[str, list[float | None]] = {}

    for rid in ids:
        metadata = _load_run_artifact_or_raise(
            rid,
            "metadata.json",
            corrupt_message=f"Corrupt metadata for run: {rid}",
            not_found_message=f"Run not found: {rid}",
            details={"run_id": rid},
        )

        git = metadata.get("git", {}) if isinstance(metadata.get("git"), dict) else {}
        runs_meta.append(
            {
                "run_id": rid,
                "short_sha": git.get("short_sha", ""),
                "branch": git.get("branch", ""),
                "timestamp": metadata.get("timestamp", ""),
            }
        )

        # A missing results.json is tolerated (the run simply contributes no
        # entries), so only the corrupt case maps to an error here.
        results = _load_run_artifact_or_raise(
            rid,
            "results.json",
            corrupt_message=f"Corrupt results for run: {rid}",
            details={"run_id": rid},
        )
        if not isinstance(results, list):
            continue

        for row in results:
            eid = row.get("entry_id", "")
            if entry_id and eid != entry_id:
                continue
            value = _get_metric_value(row.get("result", {}), metric)
            if eid not in all_entries:
                all_entries[eid] = [None] * len(runs_meta[:-1])
            all_entries[eid].append(value)

        for eid in all_entries:
            if len(all_entries[eid]) < len(runs_meta):
                all_entries[eid].append(None)

    entries_out = [{"entry_id": eid, "values": vals} for eid, vals in sorted(all_entries.items())]

    return JSONResponse(
        {
            "metric": metric,
            "runs": runs_meta,
            "entries": entries_out,
        }
    )


@benchmark_router.get("/perf/runs/{run_id}", responses={404: {"model": ApiErrorEnvelope}})
def get_perf_run_detail(run_id: str) -> JSONResponse:
    """Return full performance benchmark results for a single run."""
    _require_valid_run_id(run_id)
    data = _load_run_artifact_or_raise(
        run_id,
        "results.json",
        base=PERF_RUNS_DIR,
        corrupt_message="Corrupt results for perf run",
        not_found_message="Perf run not found",
    )

    return JSONResponse({"run_id": run_id, "data": data})


@benchmark_router.get("/tolerances")
def get_tolerances() -> JSONResponse:
    """Return metric tolerance definitions for frontend metric selectors."""
    out = {}
    for key, tol in METRIC_TOLERANCES.items():
        out[key] = {"absolute": tol.absolute, "relative": tol.relative}
    return JSONResponse({"tolerances": out})
