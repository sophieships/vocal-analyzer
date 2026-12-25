"""Score a recorded session: ``python -m benchmarks.experiments.microphone_session.scorer DIR``."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from benchmarks.experiments.microphone_session.replay import measure_session, pairs_of
from benchmarks.experiments.microphone_session.rules import FAKES, READINGS, RULES_VERSION, judge
from benchmarks.experiments.microphone_session.store import Session


def heard_pairs(session: Session) -> dict[str, bool] | None:
    """The listening step's answers per pair, or ``None`` before it is complete."""
    path = session.folder / "listening.json"
    if not path.exists():
        return None
    answers: dict[str, bool] = json.loads(path.read_text(encoding="utf-8"))["heard"]
    return answers


def score(session: Session) -> dict[str, Any]:
    heard = heard_pairs(session)
    measured = measure_session(session)
    pairs, dropped = pairs_of(session, measured, heard)
    verdicts, problem = judge(pairs)
    return {
        "rules_version": RULES_VERSION,
        "provisional": heard is None,
        "session_problem": problem,
        "verdicts": {meter: asdict(verdict) for meter, verdict in verdicts.items()},
        "dropped_pairs": dropped,
        "pairs": [asdict(pair) for pair in pairs],
        "readings": {card: asdict(value) for card, value in measured.items()},
    }


def report(result: dict[str, Any]) -> str:
    lines = ["Provisional: the listening step is not done."] if result["provisional"] else []
    if result["session_problem"]:
        lines.append(f"No reading can pass: {result['session_problem']}.")
    for title, meters in (("Readings", READINGS), ("Fakes", FAKES)):
        lines.append(title)
        for meter in meters:
            row = result["verdicts"][meter]
            lines.append(
                f"  {meter:<9}{row['verdict']:<13}{row['correct']} of {row['pairs']} right; "
                f"{row['reason']}"
            )
    for pair, reason in result["dropped_pairs"].items():
        lines.append(f"Pair {pair} left out: {reason}.")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    session = Session(parser.parse_args().folder)
    result = score(session)
    path = session.folder / "verdict.json"
    path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(report(result))


if __name__ == "__main__":
    main()
