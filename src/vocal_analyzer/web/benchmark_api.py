"""Read-only API routes for the benchmark dashboard."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from math import isfinite
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

import benchmarks.history as bench_history
import benchmarks.perf.history as perf_history
from benchmarks.paths import PUBLIC_BASELINES_DIR, RUNS_DIR
from benchmarks.perf.paths import PERF_RUNS_DIR
from benchmarks.tolerances import METRIC_TOLERANCES

logger = logging.getLogger(__name__)

benchmark_router = APIRouter()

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


def _get_metric_value(result: dict[str, Any], path: str) -> float | None:
    """Extract a metric value by dot-path from a nested result dict."""
    value: Any = result
    for part in path.split("."):
        if not isinstance(value, Mapping) or part not in value:
            return None
        value = value[part]
    if value is None:
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if isfinite(f) else None


def _flatten_metrics(result: dict[str, Any]) -> dict[str, float | None]:
    """Flatten a nested result dict into dot-path metric keys."""
    return {key: _get_metric_value(result, key) for key in METRIC_TOLERANCES}


@benchmark_router.get("/history")
def get_history(
    suite: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    """Return regression benchmark history from history.jsonl."""
    try:
        records = bench_history.read_history()
    except (OSError, ValueError):
        logger.exception("Failed to read benchmark history")
        return JSONResponse({"error": "Failed to read benchmark history"}, status_code=500)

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
    """Return performance benchmark history from perf/history.jsonl."""
    try:
        records = perf_history.read_history()
    except (OSError, ValueError):
        logger.exception("Failed to read performance history")
        return JSONResponse({"error": "Failed to read performance history"}, status_code=500)

    normalized: list[dict[str, Any]] = []
    for row in records:
        entry = dict(row)
        entry["run_id"] = _extract_run_id(str(entry.get("artifact_dir", "")))
        entry.pop("artifact_dir", None)
        normalized.append(entry)

    total = len(normalized)
    records_out = normalized[-limit:]

    return JSONResponse({"records": records_out, "total": total})


@benchmark_router.get("/runs/{run_id}")
def get_run_detail(run_id: str) -> JSONResponse:
    """Return metadata and summary for a single benchmark run."""
    if not _RUN_ID_RE.match(run_id):
        return JSONResponse({"error": "Invalid run_id format"}, status_code=422)

    metadata = _read_run_json(run_id, "metadata.json")
    if metadata is _CORRUPT:
        return JSONResponse({"error": "Corrupt metadata for run"}, status_code=500)
    if metadata is None:
        return JSONResponse({"error": "Run not found"}, status_code=404)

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


def _find_latest_baseline(suite: str) -> dict[str, dict[str, Any]] | None:
    """Load the latest baseline for a suite, keyed by entry_id."""
    if not PUBLIC_BASELINES_DIR.exists():
        return None
    suite_norm = _normalize_suite(suite)
    def _baseline_version(d: Path) -> int:
        suffix = d.name[len(suite_norm) + 2:]  # strip "{suite}-v"
        try:
            return int(suffix)
        except ValueError:
            return -1

    candidates = sorted(
        (d for d in PUBLIC_BASELINES_DIR.iterdir()
         if d.is_dir() and d.name.startswith(suite_norm + "-v")),
        key=_baseline_version,
    )
    if not candidates:
        return None
    results_path = candidates[-1] / "results.json"
    if not results_path.exists():
        return None
    try:
        data = json.loads(results_path.read_text())
    except (json.JSONDecodeError, OSError):
        logger.exception("Failed to read baseline %s", results_path)
        return None
    if not isinstance(data, list):
        return None
    return {row["entry_id"]: row for row in data if "entry_id" in row}


def _compute_metric_status(
    actual: float | None,
    expected: float | None,
    metric_key: str,
) -> dict[str, Any]:
    """Compare actual vs expected using tolerances. Returns status info."""
    if actual is None or expected is None:
        return {"status": "unknown", "expected": expected, "delta": None, "allowed": None}
    tol = METRIC_TOLERANCES.get(metric_key)
    if tol is None:
        return {"status": "unknown", "expected": expected, "delta": None, "allowed": None}
    delta = abs(actual - expected)
    allowed = tol.allowed_delta(expected)
    status = "pass" if delta <= allowed else "fail"
    return {
        "status": status,
        "expected": expected,
        "delta": round(delta, 2),
        "allowed": round(allowed, 2),
    }


_KEY_METRICS = [
    "pitch.median", "pitch.mean", "pitch.std_dev",
    "formants.f1_median", "formants.f2_median",
    "formants.formant_dispersion_hz", "formants.vtl_cm",
    "harmonicity.mean_hnr_db", "voice_quality.cpps_db",
]


@benchmark_router.get("/runs/{run_id}/results")
def get_run_results(
    run_id: str,
    entry_id: str | None = Query(None),
) -> JSONResponse:
    """Return per-file result rows for a single run."""
    if not _RUN_ID_RE.match(run_id):
        return JSONResponse({"error": "Invalid run_id format"}, status_code=422)

    results = _read_run_json(run_id, "results.json")
    if results is _CORRUPT:
        return JSONResponse({"error": "Corrupt results.json"}, status_code=500)
    if results is None:
        return JSONResponse({"error": "Run not found"}, status_code=404)

    if not isinstance(results, list):
        return JSONResponse({"error": "Malformed results"}, status_code=500)

    metadata = _read_run_json(run_id, "metadata.json")
    suite = ""
    if isinstance(metadata, dict):
        suite = str(metadata.get("suite", ""))
    baseline_index = _find_latest_baseline(suite) if suite else None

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
            metric_details[key] = {
                "value": actual,
                **_compute_metric_status(actual, expected, key),
            }

        rows.append({
            "entry_id": eid,
            "dataset": row.get("dataset"),
            "bucket": row.get("bucket"),
            "speaker_id": row.get("speaker_id"),
            "classifications": row.get("classifications", {}),
            "summary": row.get("summary", ""),
            "metrics": metrics,
            "metric_details": metric_details,
        })

    failures_raw = _read_run_json(run_id, "failures.json")
    failures_corrupt = failures_raw is _CORRUPT
    failures = failures_raw if isinstance(failures_raw, list) else []

    response: dict[str, Any] = {
        "run_id": run_id,
        "results": rows,
        "failures": failures,
        "has_baseline": baseline_index is not None,
    }
    if failures_corrupt:
        response["failures_corrupt"] = True
    return JSONResponse(response)


@benchmark_router.get("/compare")
def get_compare(
    metric: str = Query(...),
    run_ids: str = Query(...),
    entry_id: str | None = Query(None),
) -> JSONResponse:
    """Compare a metric across multiple runs for drill-down charts."""
    if metric not in METRIC_TOLERANCES:
        return JSONResponse({"error": f"Unknown metric: {metric}"}, status_code=422)

    ids = [r.strip() for r in run_ids.split(",") if r.strip()]
    if len(ids) > 10:
        return JSONResponse(
            {"error": "Maximum 10 runs per comparison"}, status_code=422
        )
    for rid in ids:
        if not _RUN_ID_RE.match(rid):
            return JSONResponse(
                {"error": f"Invalid run_id format: {rid}"}, status_code=422
            )

    runs_meta: list[dict[str, Any]] = []
    all_entries: dict[str, list[float | None]] = {}

    for rid in ids:
        metadata = _read_run_json(rid, "metadata.json")
        if metadata is _CORRUPT:
            return JSONResponse({"error": f"Corrupt metadata for run: {rid}"}, status_code=500)
        if metadata is None:
            return JSONResponse({"error": f"Run not found: {rid}"}, status_code=404)

        git = metadata.get("git", {}) if isinstance(metadata.get("git"), dict) else {}
        runs_meta.append({
            "run_id": rid,
            "short_sha": git.get("short_sha", ""),
            "branch": git.get("branch", ""),
            "timestamp": metadata.get("timestamp", ""),
        })

        results = _read_run_json(rid, "results.json")
        if results is _CORRUPT:
            return JSONResponse({"error": f"Corrupt results for run: {rid}"}, status_code=500)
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

    entries_out = [
        {"entry_id": eid, "values": vals}
        for eid, vals in sorted(all_entries.items())
    ]

    return JSONResponse({
        "metric": metric,
        "runs": runs_meta,
        "entries": entries_out,
    })


@benchmark_router.get("/perf/runs/{run_id}")
def get_perf_run_detail(run_id: str) -> JSONResponse:
    """Return full performance benchmark results for a single run."""
    if not _RUN_ID_RE.match(run_id):
        return JSONResponse({"error": "Invalid run_id format"}, status_code=422)

    data = _read_run_json(run_id, "results.json", base=PERF_RUNS_DIR)
    if data is _CORRUPT:
        return JSONResponse({"error": "Corrupt results for perf run"}, status_code=500)
    if data is None:
        return JSONResponse({"error": "Perf run not found"}, status_code=404)

    return JSONResponse({"run_id": run_id, "data": data})


@benchmark_router.get("/tolerances")
def get_tolerances() -> JSONResponse:
    """Return metric tolerance definitions for frontend metric selectors."""
    out = {}
    for key, tol in METRIC_TOLERANCES.items():
        out[key] = {"absolute": tol.absolute, "relative": tol.relative}
    return JSONResponse({"tolerances": out})
