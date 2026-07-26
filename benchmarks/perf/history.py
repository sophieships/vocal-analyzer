"""View performance benchmark history and compare runs.

Usage::

    uv run python -m benchmarks.perf.history
    uv run python -m benchmarks.perf.history --limit 20
    uv run python -m benchmarks.perf.history --compare 20260401T1800 20260328T1030
"""

from __future__ import annotations

import argparse
import json
import warnings
from pathlib import Path

from benchmarks.perf.paths import PERF_HISTORY_FILE, PERF_RUNS_DIR
from benchmarks.reporting import write_json

WARN_THRESHOLD = 0.15  # 15% slower triggers a warning
FAIL_THRESHOLD = 0.30  # 30% slower triggers a failure


# ---- history I/O -------------------------------------------------------------


def read_history() -> list[dict[str, object]]:
    """Read the performance history log, oldest first."""
    if not PERF_HISTORY_FILE.exists():
        return []
    rows: list[dict[str, object]] = []
    try:
        contents = PERF_HISTORY_FILE.read_text()
    except OSError as exc:
        raise ValueError(f"Failed to read history file {PERF_HISTORY_FILE}: {exc}") from exc
    for line_number, line in enumerate(contents.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            warnings.warn(
                f"Skipping malformed performance history row {line_number} in {PERF_HISTORY_FILE}.",
                stacklevel=2,
            )
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def render_history(limit: int = 10) -> str:
    """Render the most recent performance runs as a text table."""
    rows = read_history()[-limit:]
    if not rows:
        return "No performance benchmark history yet."

    header = (
        f"{'Timestamp':<22} {'Branch':<16} {'SHA':<8} {'Machine':<14} "
        f"{'Fixture':>8} {'both(ms)':>9} {'whole(ms)':>10} {'RSS(MB)':>8} {'Linear':>7}"
    )
    lines = ["Recent performance benchmarks:", "", header, "-" * len(header)]

    for row in reversed(rows):
        ts = str(row.get("timestamp", "?"))[:20]
        branch = str(row.get("branch", "?"))[:15]
        sha = str(row.get("short_sha", "?"))
        machine = str(row.get("machine", "?"))[:13]
        dur = row.get("fixture_duration_s", "?")
        both = row.get("both_median_ms", "?")
        whole = row.get("whole_median_ms", "?")
        rss = row.get("peak_rss_mb", "?")
        linear = "yes" if row.get("scaling_linear") else "no"
        lines.append(
            f"{ts:<22} {branch:<16} {sha:<8} {machine:<14} "
            f"{dur!s:>7}s {both!s:>9} {whole!s:>10} {rss!s:>8} {linear:>7}"
        )

    return "\n".join(lines)


# ---- run comparison ----------------------------------------------------------


def _find_run_dir(prefix: str) -> Path:
    """Find a run directory matching a timestamp prefix."""
    if not PERF_RUNS_DIR.exists():
        raise FileNotFoundError("No performance run artifacts found.")
    matches = sorted(p for p in PERF_RUNS_DIR.iterdir() if p.name.startswith(prefix))
    if not matches:
        raise FileNotFoundError(f"No run directory matching prefix '{prefix}'.")
    if len(matches) > 1:
        names = ", ".join(m.name for m in matches[:5])
        raise ValueError(f"Ambiguous prefix '{prefix}': matches {names}")
    return matches[0]


def _load_run(run_dir: Path) -> dict[str, object]:
    """Load results.json from a run directory."""
    results_path = run_dir / "results.json"
    if not results_path.exists():
        raise FileNotFoundError(f"No results.json in {run_dir}")
    try:
        payload = json.loads(results_path.read_text())
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in {results_path}: {exc.msg}") from exc
    if not isinstance(payload, dict):
        raise ValueError(f"Expected JSON object in {results_path}")
    return payload


def _fraction_change(before: float, after: float) -> float:
    """Compute fractional change from *before* to *after*."""
    if before == 0:
        return 0.0
    return (after - before) / before


def _mapping_field(
    payload: dict[str, object],
    field: str,
    *,
    context: str,
) -> dict[str, object]:
    value = payload.get(field, {})
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Expected object for {context}.{field}")
    return value


def _mapping_value(value: object, *, context: str) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError(f"Expected object for {context}")
    return value


def compare_runs(prefix_a: str, prefix_b: str) -> dict[str, object]:
    """Compare two performance runs by timestamp prefix.

    Returns a comparison payload with per-metric changes and severity
    flags, and writes ``comparison.json`` to both run directories.
    """
    dir_a = _find_run_dir(prefix_a)
    dir_b = _find_run_dir(prefix_b)
    run_a = _load_run(dir_a)
    run_b = _load_run(dir_b)

    findings: list[dict[str, object]] = []

    # Compare analysis modes.
    analysis_a = _mapping_field(run_a, "analysis", context=dir_a.name)
    analysis_b = _mapping_field(run_b, "analysis", context=dir_b.name)
    modes_a = _mapping_field(analysis_a, "modes", context=f"{dir_a.name}.analysis")
    modes_b = _mapping_field(analysis_b, "modes", context=f"{dir_b.name}.analysis")

    for mode in ("whole", "per_vowel", "both"):
        mode_a = _mapping_value(
            modes_a.get(mode, {}),
            context=f"{dir_a.name}.analysis.modes.{mode}",
        )
        mode_b = _mapping_value(
            modes_b.get(mode, {}),
            context=f"{dir_b.name}.analysis.modes.{mode}",
        )
        before = float(mode_a.get("median_ms", 0))
        after = float(mode_b.get("median_ms", 0))
        if before == 0:
            continue
        change = _fraction_change(before, after)
        severity = "ok"
        if change > FAIL_THRESHOLD:
            severity = "fail"
        elif change > WARN_THRESHOLD:
            severity = "warn"
        findings.append(
            {
                "metric": f"{mode}_median_ms",
                "before": before,
                "after": after,
                "change_pct": round(change * 100, 1),
                "severity": severity,
            }
        )

    # Compare memory.
    mem_a = _mapping_field(run_a, "memory", context=dir_a.name)
    mem_b = _mapping_field(run_b, "memory", context=dir_b.name)
    rss_before = float(mem_a.get("peak_rss_mb", 0))
    rss_after = float(mem_b.get("peak_rss_mb", 0))
    if rss_before > 0:
        change = _fraction_change(rss_before, rss_after)
        severity = "ok"
        if change > FAIL_THRESHOLD:
            severity = "fail"
        elif change > WARN_THRESHOLD:
            severity = "warn"
        findings.append(
            {
                "metric": "peak_rss_mb",
                "before": rss_before,
                "after": rss_after,
                "change_pct": round(change * 100, 1),
                "severity": severity,
            }
        )

    # Exercise scoring is a distinct realtime lane: comparing its packet p95
    # keeps scoring regressions visible even when the unscored engine lane is
    # unchanged. Older artifacts simply omit the lane and remain comparable on
    # the metrics they share.
    exercise_a = _mapping_field(run_a, "realtime_exercise", context=dir_a.name)
    exercise_b = _mapping_field(run_b, "realtime_exercise", context=dir_b.name)
    exercise_before = float(exercise_a.get("p95_ms", 0))
    exercise_after = float(exercise_b.get("p95_ms", 0))
    if exercise_before > 0:
        if exercise_after > 0:
            change = _fraction_change(exercise_before, exercise_after)
            severity = "ok"
            if change > FAIL_THRESHOLD:
                severity = "fail"
            elif change > WARN_THRESHOLD:
                severity = "warn"
            change_pct = round(change * 100, 1)
        else:
            # Once a baseline run records this lane, losing its result is a
            # regression rather than backward-compatible absence. A 100%
            # sentinel keeps the finding renderable by the shared table while
            # ``after=0`` makes the missing/empty result explicit.
            severity = "fail"
            change_pct = 100.0
        findings.append(
            {
                "metric": "realtime_exercise_p95_ms",
                "before": exercise_before,
                "after": exercise_after,
                "change_pct": change_pct,
                "severity": severity,
            }
        )

    if not findings:
        raise ValueError(f"No comparable metrics found between {dir_a.name} and {dir_b.name}.")

    has_regression = any(f["severity"] in ("warn", "fail") for f in findings)

    result = {
        "run_a": dir_a.name,
        "run_b": dir_b.name,
        "findings": findings,
        "has_regression": has_regression,
    }

    # Persist to both run directories.
    for run_dir in (dir_a, dir_b):
        write_json(run_dir / "comparison.json", result)

    return result


def render_comparison(result: dict[str, object]) -> str:
    """Render a comparison result as a text table."""
    lines = [
        f"Comparing {result['run_a']} -> {result['run_b']}:",
        "",
        f"{'Metric':<22} {'Before':>10} {'After':>10} {'Change':>8} {'Status':>8}",
        "-" * 62,
    ]
    for f in result.get("findings", []):
        change_str = f"{f['change_pct']:+.1f}%"
        status = {"ok": "ok", "warn": "WARN", "fail": "FAIL"}.get(f["severity"], "?")
        before_str = str(f["before"])
        after_str = str(f["after"])
        lines.append(
            f"{f['metric']:<22} {before_str:>10} {after_str:>10} {change_str:>8} {status:>8}"
        )

    if result.get("has_regression"):
        lines.extend(["", "Regressions detected."])
    else:
        lines.extend(["", "No regressions."])

    return "\n".join(lines)


# ---- CLI ---------------------------------------------------------------------


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="Number of recent runs to show.")
    parser.add_argument(
        "--compare",
        nargs=2,
        metavar=("RUN_A", "RUN_B"),
        help="Compare two runs by timestamp prefix.",
    )
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        if args.compare:
            result = compare_runs(args.compare[0], args.compare[1])
            print(render_comparison(result))
        else:
            print(render_history(limit=args.limit))
    except (FileNotFoundError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
