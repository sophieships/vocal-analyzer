"""Go back to an old release after upgrading to the current code, then forward again.

    python3 tests/e2e/upgrade-rehearsal/going_back.py [--from v0.3.0]

For each release: upgrade a copy, add a recording and a practice take, start the old
release on the same folders and add a recording there if it runs, then start the current
code again. Also puts the folders from before the upgrade back, which is the way back the
docs give, and checks that the old release then shows everything.
"""

from __future__ import annotations

import argparse
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import interrupt
import lab
import rehearse

GOAL = {"goal_profile": "feminine_reference"}


def record(version: str, server: lab.Server, take: int) -> str:
    """Upload one recording, wait for it, and say how it ended."""
    file = {"file": (f"going back {take}.wav", lab.voice(take))}
    old = version == "v0.1.0"
    answer = server.call("POST", "/upload" if old else "/jobs", GOAL, file)
    if answer.status >= 300:
        return f"HTTP {answer.status} {answer.body[:200]!r}"
    job = answer.json()["job_id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        state = server.call("GET", f"/status/{job}" if old else f"/jobs/{job}")
        status = state.json().get("status") if state.status == 200 else f"HTTP {state.status}"
        if status in ("done", "error", "complete", "completed", "failed"):
            return str(status)
        time.sleep(0.2)
    return f"still {status}"


def practice(server: lab.Server) -> int:
    body = {"record_id": str(uuid.uuid4()), "duration_seconds": 21, "exercise": "hum",
            "median_pitch_hz": 199, "self_rating": 4, "feedback_mode": "guide"}  # fmt: skip
    return server.call("POST", "/practice-records", body).status


def said(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    errors = [line for line in lines if "Error" in line or "error" in line]
    return (errors or lines or ["(nothing)"])[-1][:400]


def go_back(version: str) -> tuple[list[str], int]:
    """The lines to print, and how many ways something was lost."""
    lines: list[str] = []
    lost = 0

    def compare(what: str, before: lab.Library, after: lab.Library, counts: bool = True) -> None:
        nonlocal lost
        changes = lab.differences(before, after)
        lost += bool(changes) and counts
        lines.append(
            f"  {what}: "
            f"{'nothing lost or changed' if not changes else f'{len(changes)} differences'}"
        )
        lines.extend(f"    - {line}" for line in lab.summarize(changes, 8))

    program, current = lab.install(version), lab.install(lab.CURRENT)
    seeded = rehearse.library_of(version, interrupt.RECORDINGS)
    before = rehearse.read(version, seeded.copy(interrupt.folder(f"{version} back before")))
    home = seeded.copy(interrupt.folder(f"{version} back"))
    if version == "v0.1.0":
        interrupt.rebuild(home)
    with lab.serving(current, home) as server:
        lines.append(
            f"  current: new recording {record(lab.CURRENT, server, 811)}, "
            f"new take HTTP {practice(server)}"
        )
        upgraded = lab.read_library(server)
    rows = lab.tables(home.data / "jobs.db")

    server = lab.start(program, home, wait=False)
    ran = False
    try:
        lab.until_ready(server)
        ran = True
    except RuntimeError as error:
        lines.append(
            f"  {version} does not start: exit {server.process.poll()}: {said(str(error))}"
        )
    if ran:
        back = lab.read_library(server)
        lines.append(
            f"  {version} starts and shows {len(back.recordings)} recordings, "
            f"{len(back.practice)} takes"
        )
        compare(f"{version} against the upgraded library", upgraded, back, counts=False)
        lines.append(f"  recording made with {version}: {record(version, server, 822)}")
        with_new = lab.read_library(server)
        made = sorted(set(with_new.recordings) - set(back.recordings))
        lines.append(f"  {version} then shows {len(with_new.recordings)} recordings")
        server.stop()
        log = server.log.read_text()
        if "Error" in log:
            lines.append(f"  {version} logged: {said(log)}")
    history = lab.cli(program, home, "history")
    words = said(history.stdout + history.stderr) if history.returncode else "works"
    lines.append(f"  {version} history command: exit {history.returncode}: {words}")
    lines.append(
        f"  database before and after {version}: {rows} -> {lab.tables(home.data / 'jobs.db')}"
    )

    forward = rehearse.read(lab.CURRENT, home)
    if ran:
        there = [name for name in made if name in forward.recordings]
        lines.append(
            f"  current again: {len(there)} of {len(made)} recordings made with {version} are there"
        )
        if len(there) < len(made):
            migrated = interrupt.rebuild(home)
            lines.append(
                f"  rebuild: exit {migrated.returncode}: "
                f"{' / '.join(migrated.stdout.splitlines())[:300]}"
            )
            forward = rehearse.read(lab.CURRENT, home)
            there = [name for name in made if name in forward.recordings]
            lines.append(f"  after the rebuild: {len(there)} of {len(made)} are there")
            lost += len(there) < len(made)
        for name in there:  # The new recording is no difference; everything else must match.
            forward.recordings.pop(name)
    compare("current again against the upgraded library", upgraded, forward)

    # Printed, not counted: an old release rewrites config.toml with only the settings it
    # knows, and nothing in the current code can stop a release that is already out.
    with lab.serving(current, home) as server:
        server.call("PUT", "/config", {"pitch_floor": 90})
        chosen = lab.read_library(server)
    lab.cli(program, home, "config", "set", "whisper-model", "small")
    changed = rehearse.read(lab.CURRENT, home)
    compare(f"after setting only whisper-model with {version}", chosen, changed, counts=False)

    restored = seeded.copy(interrupt.folder(f"{version} back restored"))
    compare(
        f"{version} on the folders from before the upgrade",
        before,
        rehearse.read(version, restored),
    )
    return lines, lost


def attempt(version: str) -> tuple[list[str], int]:
    try:
        return go_back(version)
    except Exception as error:  # noqa: BLE001 - one point's failure must not hide the others.
        return [f"  the rehearsal stopped: {type(error).__name__}: {error}"], 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="versions", action="append", choices=lab.RELEASES)
    versions = parser.parse_args().versions or list(reversed(lab.RELEASES))
    started = time.monotonic()
    failed = 0
    with ThreadPoolExecutor(3) as pool:
        for version, (lines, lost) in zip(versions, pool.map(attempt, versions), strict=True):
            print(f"{version}: {'nothing lost' if not lost else 'LOST OR CHANGED'}")
            print("\n".join(lines), flush=True)
            failed += bool(lost)
    print(
        f"{len(versions) - failed} of {len(versions)} lose nothing; "
        f"{time.monotonic() - started:.0f} s"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
