"""Append-only local benchmark history."""

from __future__ import annotations

import argparse
import json

from benchmarks.paths import HISTORY_FILE, ensure_layout


def append_history(record: dict[str, object]) -> None:
    """Append one run record to the local history log."""
    ensure_layout()
    with HISTORY_FILE.open("a") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def read_history() -> list[dict[str, object]]:
    """Read the local run history, newest last."""
    if not HISTORY_FILE.exists():
        return []
    return [json.loads(line) for line in HISTORY_FILE.read_text().splitlines() if line.strip()]


def render_history(limit: int = 10) -> str:
    """Render the most recent benchmark runs as text."""
    rows = read_history()[-limit:]
    if not rows:
        return "No benchmark history yet."

    lines = ["Recent benchmark runs:", ""]
    for row in reversed(rows):
        mode = row.get("mode", "run")
        lines.append(
            f"- {row['timestamp']} | {row['branch']}@{row['short_sha']} | "
            f"{row['suite']} [{mode}] | pass={row['pass_count']} "
            f"warn={row['warn_count']} fail={row['fail_count']} | "
            f"{row['artifact_dir']}"
        )
    return "\n".join(lines)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=10, help="Number of recent runs to show.")
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    print(render_history(limit=args.limit))


if __name__ == "__main__":
    main()
