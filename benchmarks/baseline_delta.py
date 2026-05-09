"""Generate a human-readable delta summary between two blessed baselines.

A bless commit shifts a pile of JSON and gives reviewers no fast way to see
what actually changed. This module produces a deterministic Markdown digest
showing per-metric shifts, classification flips, and entry-level appearances
so a reviewer can approve (or reject) a bless without diffing raw results.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import cast

from benchmarks.models import BenchmarkResultRow
from benchmarks.suites import baseline_root
from benchmarks.tolerances import METRIC_TOLERANCES

METRIC_PATHS: tuple[str, ...] = tuple(sorted(METRIC_TOLERANCES.keys()))


def _baseline_results_path(baseline_name: str, suite_name: str) -> Path:
    return baseline_root(suite_name) / baseline_name / "results.json"


def _read_results(path: Path) -> list[BenchmarkResultRow]:
    payload = json.loads(path.read_text())
    if not isinstance(payload, list):
        raise ValueError(
            f"Baseline results at {path} must be a JSON list, got {type(payload).__name__}."
        )
    return cast(list[BenchmarkResultRow], payload)


def _get_metric(row: BenchmarkResultRow, path: str) -> float | None:
    value: object = row["result"]
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            return None
        value = value[part]
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _metric_shift_rows(
    from_by_id: dict[str, BenchmarkResultRow],
    to_by_id: dict[str, BenchmarkResultRow],
    common_ids: list[str],
) -> list[tuple[str, int, float, float, float]]:
    rows: list[tuple[str, int, float, float, float]] = []
    for metric_path in METRIC_PATHS:
        deltas: list[float] = []
        for entry_id in common_ids:
            before = _get_metric(from_by_id[entry_id], metric_path)
            after = _get_metric(to_by_id[entry_id], metric_path)
            if before is None or after is None:
                continue
            deltas.append(after - before)
        if not deltas:
            continue
        mean_delta = statistics.fmean(deltas)
        median_delta = statistics.median(deltas)
        max_abs = max(abs(delta) for delta in deltas)
        rows.append((metric_path, len(deltas), mean_delta, median_delta, max_abs))
    return rows


def _classification_flips(
    from_by_id: dict[str, BenchmarkResultRow],
    to_by_id: dict[str, BenchmarkResultRow],
    common_ids: list[str],
) -> list[tuple[str, str, str, str]]:
    flips: list[tuple[str, str, str, str]] = []
    for entry_id in common_ids:
        before = from_by_id[entry_id].get("classifications", {}) or {}
        after = to_by_id[entry_id].get("classifications", {}) or {}
        for metric_name in sorted(set(before) | set(after)):
            before_label = before.get(metric_name)
            after_label = after.get(metric_name)
            if before_label == after_label:
                continue
            flips.append(
                (
                    entry_id,
                    metric_name,
                    str(before_label) if before_label is not None else "<absent>",
                    str(after_label) if after_label is not None else "<absent>",
                )
            )
    return flips


def _format_signed(value: float, digits: int = 2) -> str:
    return f"{value:+.{digits}f}"


def render_delta(
    from_rows: list[BenchmarkResultRow],
    to_rows: list[BenchmarkResultRow],
    *,
    from_name: str,
    to_name: str,
) -> str:
    """Render a Markdown delta between two baseline result bundles."""
    from_by_id = {row["entry_id"]: row for row in from_rows}
    to_by_id = {row["entry_id"]: row for row in to_rows}
    common_ids = sorted(set(from_by_id) & set(to_by_id))
    only_before = sorted(set(from_by_id) - set(to_by_id))
    only_after = sorted(set(to_by_id) - set(from_by_id))

    lines: list[str] = [
        f"# Baseline delta: `{from_name}` → `{to_name}`",
        "",
        f"- Entries in common: {len(common_ids)}",
        f"- Entries only in `{from_name}`: {len(only_before)}",
        f"- Entries only in `{to_name}`: {len(only_after)}",
        "",
    ]

    metric_rows = _metric_shift_rows(from_by_id, to_by_id, common_ids)
    lines.extend(["## Metric shifts", ""])
    if metric_rows:
        lines.append("| Metric | Count | Mean Δ | Median Δ | Max \\|Δ\\| |")
        lines.append("|---|---|---|---|---|")
        for metric_path, count, mean_delta, median_delta, max_abs in metric_rows:
            lines.append(
                "| "
                + " | ".join(
                    [
                        f"`{metric_path}`",
                        str(count),
                        _format_signed(mean_delta),
                        _format_signed(median_delta),
                        f"{max_abs:.2f}",
                    ]
                )
                + " |"
            )
    else:
        lines.append("_No numeric metrics in common between the two baselines._")
    lines.append("")

    flips = _classification_flips(from_by_id, to_by_id, common_ids)
    lines.extend(["## Classification flips", ""])
    if flips:
        lines.append("| entry_id | metric | from | to |")
        lines.append("|---|---|---|---|")
        for entry_id, metric_name, before_label, after_label in flips:
            lines.append(
                f"| `{entry_id}` | `{metric_name}` | {before_label} | {after_label} |"
            )
    else:
        lines.append("_None._")
    lines.append("")

    if only_before or only_after:
        lines.append("## Entry changes")
        lines.append("")
        if only_before:
            lines.append(f"Removed from `{to_name}`:")
            lines.extend(f"- `{entry_id}`" for entry_id in only_before)
            lines.append("")
        if only_after:
            lines.append(f"Added in `{to_name}`:")
            lines.extend(f"- `{entry_id}`" for entry_id in only_after)
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def generate(
    from_name: str,
    to_name: str,
    *,
    suite_name: str,
) -> str:
    """Resolve both baselines by name and render the Markdown delta."""
    from_rows = _read_results(_baseline_results_path(from_name, suite_name))
    to_rows = _read_results(_baseline_results_path(to_name, suite_name))
    return render_delta(from_rows, to_rows, from_name=from_name, to_name=to_name)


def _infer_suite_name(baseline_name: str) -> str:
    for suite in (
        "sustained-vowel",
        "public-seed",
        "public-open",
        "gold-standard",
        "pvqd-pilot",
    ):
        if baseline_name.startswith(suite + "-"):
            return suite
    raise ValueError(f"Cannot infer suite from baseline name: {baseline_name}")


def _parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "from_baseline",
        help="Earlier blessed baseline name (e.g. public-seed-v15).",
    )
    parser.add_argument(
        "to_baseline",
        help="Later blessed baseline name (e.g. public-seed-v16).",
    )
    parser.add_argument(
        "--suite",
        default=None,
        help="Override the suite inferred from the baseline names.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Write the Markdown to this path instead of stdout.",
    )
    return parser.parse_args(list(argv))


def main(argv: Iterable[str] | None = None) -> int:
    try:
        args = _parse_args(sys.argv[1:] if argv is None else argv)
        from_suite = args.suite or _infer_suite_name(args.from_baseline)
        to_suite = args.suite or _infer_suite_name(args.to_baseline)
        if from_suite != to_suite:
            raise ValueError(
                f"Cannot diff baselines across suites: {from_suite} vs {to_suite}. "
                "Pass --suite to force one."
            )
        markdown = generate(args.from_baseline, args.to_baseline, suite_name=from_suite)
        if args.out is None:
            sys.stdout.write(markdown)
        else:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(markdown)
        return 0
    except (FileNotFoundError, ValueError, OSError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    raise SystemExit(main())
