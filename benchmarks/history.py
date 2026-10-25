"""Append-only local benchmark history."""

from __future__ import annotations

import argparse
import json
import warnings
from typing import TypedDict

from benchmarks.models import EnvironmentMetadata, GitMetadata
from benchmarks.paths import HISTORY_FILE, ensure_layout


class HistoryRecord(TypedDict):
    """Append-only benchmark history row."""

    mode: str
    timestamp: str
    suite: str
    baseline_version: str
    branch: str
    short_sha: str
    dirty: bool
    machine: str
    python_version: str
    parselmouth_version: str
    pass_count: int
    warn_count: int
    fail_count: int
    artifact_dir: str


def build_history_record(
    *,
    mode: str,
    timestamp: str,
    suite: str,
    baseline_version: str,
    git: GitMetadata,
    environment: EnvironmentMetadata,
    pass_count: int,
    warn_count: int,
    fail_count: int,
    artifact_dir: str,
) -> HistoryRecord:
    """Build one normalized history record payload."""
    return {
        "mode": mode,
        "timestamp": timestamp,
        "suite": suite,
        "baseline_version": baseline_version,
        "branch": git.get("branch", "unknown"),
        "short_sha": git.get("short_sha", "unknown"),
        "dirty": git.get("dirty", False),
        "machine": environment.get("machine", "unknown"),
        "python_version": environment.get("python_version", "unknown"),
        "parselmouth_version": environment.get("parselmouth_version", "unknown"),
        "pass_count": pass_count,
        "warn_count": warn_count,
        "fail_count": fail_count,
        "artifact_dir": artifact_dir,
    }


def append_history(record: HistoryRecord) -> None:
    """Append one run record to the local history log."""
    ensure_layout()
    with HISTORY_FILE.open("a") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def read_history() -> list[HistoryRecord]:
    """Read the local run history, newest last."""
    if not HISTORY_FILE.exists():
        return []
    rows: list[HistoryRecord] = []
    for line_number, line in enumerate(HISTORY_FILE.read_text().splitlines(), start=1):
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            warnings.warn(
                f"Skipping malformed history row {line_number} in {HISTORY_FILE}.",
                stacklevel=2,
            )
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def render_history(limit: int = 10) -> str:
    """Render the most recent benchmark runs as text."""
    rows = read_history()[-limit:]
    if not rows:
        return "No benchmark history yet."

    lines = ["Recent benchmark runs:", ""]
    for row in reversed(rows):
        mode = str(row.get("mode", "run"))
        timestamp = str(row.get("timestamp", "<unknown-timestamp>"))
        branch = str(row.get("branch", "unknown"))
        short_sha = str(row.get("short_sha", "unknown"))
        suite = str(row.get("suite", "unknown"))
        pass_count = row.get("pass_count", "?")
        warn_count = row.get("warn_count", "?")
        fail_count = row.get("fail_count", "?")
        artifact_dir = str(row.get("artifact_dir", "<unknown-artifact-dir>"))
        lines.append(
            f"- {timestamp} | {branch}@{short_sha} | "
            f"{suite} [{mode}] | pass={pass_count} "
            f"warn={warn_count} fail={fail_count} | "
            f"{artifact_dir}"
        )
    return "\n".join(lines)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="Number of recent runs to show.")
    return parser.parse_args()


def main() -> None:
    try:
        args = _parse_args()
        print(render_history(limit=args.limit))
    except (FileNotFoundError, RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
