"""Baseline and stability helpers for benchmark runs."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

from benchmarks.paths import PUBLIC_BASELINES_DIR
from benchmarks.run import run_public_suite


def _read_json(path: Path) -> object:
    return json.loads(path.read_text())


def _normalized_result_payload(row: dict[str, object]) -> dict[str, object]:
    payload = json.loads(json.dumps(row))
    payload["analysis_path"] = "<normalized>"
    payload["result"]["timestamp"] = "<timestamp>"
    payload["result"]["audio_info"]["file_path"] = "<audio-path>"
    return payload


def compare_exact_rows(
    first_rows: list[dict[str, object]],
    second_rows: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Return exact-stability mismatches after stripping non-semantic fields."""
    mismatches: list[dict[str, object]] = []
    second_index = {row["entry_id"]: row for row in second_rows}

    for first in first_rows:
        entry_id = first["entry_id"]
        second = second_index.get(entry_id)
        if second is None:
            mismatches.append({"entry_id": entry_id, "reason": "missing_in_second_run"})
            continue
        if _normalized_result_payload(first) != _normalized_result_payload(second):
            mismatches.append({"entry_id": entry_id, "reason": "payload_mismatch"})

    return mismatches


def exact_stability_check() -> dict[str, object]:
    """Run the public suite twice and compare normalized payloads."""
    first_run = run_public_suite()
    second_run = run_public_suite()
    first_rows = _read_json(first_run / "results.json")
    second_rows = _read_json(second_run / "results.json")
    mismatches = compare_exact_rows(first_rows, second_rows)
    return {
        "first_run": str(first_run),
        "second_run": str(second_run),
        "mismatches": mismatches,
        "passed": not mismatches,
    }


def baseline_dir(name: str) -> Path:
    """Return the path for one named public baseline bundle."""
    return PUBLIC_BASELINES_DIR / name


def bless_run(run_dir: Path, baseline_name: str) -> Path:
    """Copy one run into the committed public-baseline directory."""
    destination = baseline_dir(baseline_name)
    destination.mkdir(parents=True, exist_ok=True)
    for filename in ("metadata.json", "results.json", "summary.md"):
        shutil.copy2(run_dir / filename, destination / filename)
    return destination


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("stability", help="Run the exact same suite twice and compare outputs.")

    bless = subparsers.add_parser("bless", help="Copy one run into the public baseline bundle.")
    bless.add_argument("run_dir", help="Path to a run artifact directory.")
    bless.add_argument("baseline_name", help="Name for the baseline bundle.")

    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    if args.command == "stability":
        print(json.dumps(exact_stability_check(), indent=2))
        return

    if args.command == "bless":
        print(bless_run(Path(args.run_dir), args.baseline_name))
        return

    raise ValueError(f"Unsupported command: {args.command}")


if __name__ == "__main__":
    main()
