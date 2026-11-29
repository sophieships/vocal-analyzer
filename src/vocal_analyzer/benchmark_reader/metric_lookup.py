"""Shared numeric metric policy for comparison and reporting.

Only finite int/float leaves are measurements. Missing keys, nulls, booleans,
strings, non-mapping intermediates and non-finite values are unavailable.
Comparison treats an unavailable run value as a failure when the baseline or
an expected-value contract requires that metric; unavailable baseline values
are not comparison targets.
"""

from collections.abc import Mapping
from math import isfinite

from vocal_analyzer.benchmark_reader.models import BenchmarkResultRow

MISSING_VALUE_POLICY = (
    "Finite numeric leaves only; missing, null, boolean, nonnumeric and non-finite "
    "values are unavailable. Required unavailable run metrics fail; unavailable "
    "baseline metrics are skipped."
)


def numeric_metric(payload: object, path: str) -> float | None:
    value = payload
    for part in path.split("."):
        if not isinstance(value, Mapping):
            return None
        value = value.get(part)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if isfinite(value) else None


def flatten_numeric_metrics(payload: object, prefix: str = "") -> dict[str, float]:
    """Flatten using exactly the same leaf policy as numeric_metric."""
    if not isinstance(payload, Mapping):
        return {}
    flattened: dict[str, float] = {}
    for key, value in payload.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            flattened.update(flatten_numeric_metrics(value, path))
        elif (metric := numeric_metric({"value": value}, "value")) is not None:
            flattened[path] = metric
    return flattened


def get_metric(row: BenchmarkResultRow, path: str) -> float:
    metric = numeric_metric(row.get("result"), path)
    if metric is None:
        entry_id = row.get("entry_id", "<unknown-entry>")
        raise ValueError(f"Metric lookup failed for entry '{entry_id}' at '{path}'")
    return metric


def has_metric(row: BenchmarkResultRow, path: str) -> bool:
    return numeric_metric(row.get("result"), path) is not None
