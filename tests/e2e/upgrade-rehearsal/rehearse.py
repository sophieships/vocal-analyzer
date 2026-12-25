"""Rehearse the installed app's upgrade from every published release (README.md).

    python3 tests/e2e/upgrade-rehearsal/rehearse.py upgrade [--from v0.3.0] [--recordings 110]

Every step prints what a person would find lost, changed or unreadable, and writes the
full list to ``report-<step>.json`` in the lab folder. Exits 1 when anything differs
after any step.
"""

from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import lab
import seed


def library_of(version: str, recordings: int) -> lab.Home:
    """The seeded year for a release, made once and only ever copied afterward."""
    home = lab.Home(lab.lab_folder() / "homes" / f"{version}-{recordings}")
    with lab.SEEDING[version]:
        done = home.path / "seeded"
        if not done.exists():
            if home.path.exists():
                raise RuntimeError(f"{home.path} holds an unfinished seed; remove it and run again")
            seed.year(version, lab.install(version), home, recordings)
            done.touch()
    return home


def read(version: str, home: lab.Home) -> lab.Library:
    with lab.serving(lab.install(version), home) as server:
        library = lab.read_library(server)
    library.stored = lab.stored(home)
    return library


def terminal_analyses(home: lab.Home) -> dict[str, dict[str, Any]]:
    """v0.1.0 showed command-line analyses only in ``vocal-analyzer history``, and kept their
    numbers only in ``history.json``, so its web API cannot tell whether they survive."""
    rows = json.loads((home.data / "history.json").read_text())
    return {
        row["id"]: {
            "label": row["label"],
            "timestamp": row["timestamp"],
            "analysis": row["result"],
        }
        for row in rows
        if not (home.data / "sessions" / row["id"]).exists()
    }


def upgrade(version: str, recordings: int) -> dict[str, Any]:
    """Open a year of ``version`` data with the current code the way the help describes:
    stop the old app, start the new one. Then run ``migrate --rebuild-index`` as well."""
    seeded = library_of(version, recordings)
    work = lab.lab_folder() / "work" / str(recordings)
    before = read(version, seeded.copy(work / f"{version}-before"))
    for (
        row
    ) in before.recordings.values():  # A recording without a name is now named after its file.
        row["label"] = row["label"] or row["filename"]
    terminal = terminal_analyses(seeded) if version == "v0.1.0" else {}
    before.recordings |= terminal
    home = seeded.copy(work / f"{version}-upgraded")
    first = read(lab.CURRENT, home)
    second = read(lab.CURRENT, home)
    migrated = lab.cli(lab.install(lab.CURRENT), home, "migrate", "--rebuild-index")
    third = read(lab.CURRENT, home)
    history = lab.cli(lab.install(lab.CURRENT), home, "history", "--limit", "500")
    return {
        "from": version,
        "recordings before": len(before.recordings),
        "of these, made in the terminal and listed only there": len(terminal),
        "practice takes before": len(before.practice),
        "references before": len(before.references),
        "after the upgrade": lab.differences(before, first),
        "after a second start": lab.differences(first, second),
        "migrate": (migrated.stdout + migrated.stderr).strip(),
        "after migrate": lab.differences(before, third),
        "history command": history.returncode,
        "database": lab.tables(home.data / "jobs.db"),
    }


STEPS = {"upgrade": upgrade}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=STEPS)
    parser.add_argument("--from", dest="versions", action="append", choices=lab.RELEASES)
    parser.add_argument("--recordings", type=int, default=seed.RECORDINGS)
    chosen = parser.parse_args()
    versions = chosen.versions or list(lab.RELEASES)
    lab.install(lab.CURRENT)
    started = time.monotonic()
    with ThreadPoolExecutor(len(versions)) as pool:
        reports = list(pool.map(lambda v: STEPS[chosen.step](v, chosen.recordings), versions))
    output = lab.lab_folder() / f"report-{chosen.step}.json"
    output.write_text(json.dumps(reports, indent=2, default=str))
    for report in reports:
        for name, value in report.items():
            if isinstance(value, list):
                print(f"  {name}: {'nothing lost or changed' if not value else ''}")
                for line in lab.summarize(value):
                    print(f"    - {line}")
            else:
                print(f"  {name}: {value}")
        print()
    print(f"{time.monotonic() - started:.0f} s; every difference is in {output}")
    steps = ("after the upgrade", "after a second start", "after migrate")
    return int(any(report[step] for report in reports for step in steps))


if __name__ == "__main__":
    raise SystemExit(main())
