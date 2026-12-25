"""Interrupt the upgrade to the current code at exact places, then try again.

    python3 tests/e2e/upgrade-rehearsal/interrupt.py [part of a point's name]

Each point runs the installed current program on a copy of a release's library and
stops it with a real SIGKILL just before one named database statement or file change
(or fills its disk). The second try is what a person would do: start the app again, or
run the same command again. The result must equal an upgrade nobody interrupted.
"""

from __future__ import annotations

import contextlib
import json
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import lab
import rehearse

RECORDINGS = 18
WORK = "work-interrupt"
# Python loads this module by itself from PYTHONPATH. It watches SQLite statements and the
# interpreter's own audit events, so it needs no name from the program it stops.
HOOK = """
import json, os, re, signal, sqlite3, sys
stop = json.loads(os.environ["REHEARSAL_STOP"])
seen = 0
def reached(kind, text):
    global seen
    if kind != stop["kind"]:
        return
    if stop.get("next") and seen >= stop["count"]:
        die(text)
    if re.search(stop["match"], text):
        seen += 1
        if seen == stop["count"] and not stop.get("next"):
            die(text)
def die(text):
    handle = os.open(stop["marker"], os.O_WRONLY | os.O_CREAT)
    os.write(handle, text[:300].encode())
    os.kill(os.getpid(), signal.SIGKILL)
def audit(event, arguments):
    if event == "os.rename":
        reached("file", f"rename {arguments[0]} {arguments[1]}")
    elif event == "os.remove":
        reached("file", f"remove {arguments[0]}")
connect = sqlite3.connect
def watched(database, *rest, **named):
    connection = connect(database, *rest, **named)
    name = os.path.basename(str(database))
    connection.set_trace_callback(lambda text: reached("sql", f"{name}: {text}"))
    return connection
if stop["kind"] == "sql":
    sqlite3.connect = watched
else:
    sys.addaudithook(audit)
"""


@dataclass
class Point:
    release: str
    name: str
    during: str  # "start" (the server) or "rebuild" (migrate --rebuild-index)
    stop: dict[str, Any] | None = None
    prepare: Callable[[lab.Home], None] | None = None
    trouble: Callable[[lab.Home], tuple[bool, str]] | None = None


@dataclass
class Outcome:
    point: Point
    interrupted: bool
    where: str
    second: str
    differences: list[str]
    from_old: list[str]
    start_only: str = ""
    hidden: bool = False
    smooth: list[str] = field(default_factory=list)  # What an uninterrupted upgrade changes too.


def folder(name: str) -> Path:
    path = lab.lab_folder() / WORK / name.replace(" ", "-").replace("/", "-")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def hooked(home: lab.Home, stop: dict[str, Any]) -> tuple[dict[str, str], Path]:
    hook = home.path / "hook"
    hook.mkdir(exist_ok=True)
    (hook / "sitecustomize.py").write_text(HOOK)
    marker = home.path / "stopped-at"
    order = json.dumps({"count": 1, **stop, "marker": str(marker)})
    return {"PYTHONPATH": str(hook), "REHEARSAL_STOP": order}, marker


def visit(server: lab.Server, seconds: float = 60) -> int | None:
    """Use a started server until it dies: some stores open only at the first request."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline and server.process.poll() is None:
        with contextlib.suppress(OSError):
            if server.call("GET", "/health").status == 200:
                for page in ("/sessions?limit=200", "/practice-records", "/sessions?limit=5"):
                    server.call("GET", page)
                with contextlib.suppress(subprocess.TimeoutExpired):
                    server.process.wait(2)
                break
        time.sleep(0.1)
    code = server.process.poll()
    server.stop()
    return code


def rebuild(
    home: lab.Home, extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(lab.install(lab.CURRENT)), "migrate", "--rebuild-index"],
        env={**home.environment(), **(extra or {})},
        cwd=home.path,
        capture_output=True,
        text=True,
        check=False,
    )


def kill(point: Point, home: lab.Home) -> tuple[bool, str]:
    assert point.stop is not None
    extra, marker = hooked(home, point.stop)
    if point.during == "start":
        code = visit(lab.start(lab.install(lab.CURRENT), home, wait=False, extra=extra))
    else:
        code = rebuild(home, extra).returncode
    where = marker.read_text() if marker.exists() else f"never reached (exit {code})"
    return code == -signal.SIGKILL and marker.exists(), where.replace(str(home.path) + "/", "")


def old_server_killed_working(version: str) -> Callable[[lab.Home], None]:
    """Leave what a crash of the old release leaves: a job not finished and its log not merged."""

    def prepare(home: lab.Home) -> None:
        server = lab.start(lab.install(version), home)
        path = "/upload" if version == "v0.1.0" else "/jobs"
        fields = {"goal_profile": "feminine_reference"}
        for take in (901, 902):
            answer = server.call(
                "POST", path, fields, {"file": (f"cut off {take}.wav", lab.voice(take))}
            )
            if answer.status >= 300:
                raise RuntimeError(f"upload: {answer.status} {answer.body[:200]!r}")
            if take == 901:
                time.sleep(4)  # The first finishes, so its row is new; the second is not done.
        server.stop(signal.SIGKILL)

    return prepare


def practice_as_files(home: lab.Home) -> None:
    """Practice history as the app wrote it before practice.db, from the same takes."""
    database = home.data / "practice.db"
    with contextlib.closing(sqlite3.connect(database)) as connection:
        entries = [json.loads(row[0]) for row in connection.execute("SELECT entry FROM records")]
        deleted = [row[0] for row in connection.execute("SELECT record_id FROM tombstones")]
    for suffix in ("", "-wal", "-shm"):
        database.with_name(database.name + suffix).unlink(missing_ok=True)
    (home.data / "practice_records.json").write_text(json.dumps(entries))
    (home.data / "practice_deleted_ids.json").write_text(json.dumps(deleted))


def opened_once(home: lab.Home) -> None:
    """Someone starts the new app, finds no recordings, stops it and reads the help."""
    with lab.serving(lab.install(lab.CURRENT), home):
        pass


def disk_full(home: lab.Home) -> tuple[bool, str]:
    """The folder is on a small disk of its own with a few pages left."""
    filler = home.path / "filler"
    free = shutil.disk_usage(home.path).free
    filler.write_bytes(b"0" * max(free - 48 * 1024, 0))
    code = visit(lab.start(lab.install(lab.CURRENT), home, wait=False), 30)
    log = sorted(home.path.glob("server-*.log"), key=lambda p: p.stat().st_mtime)[-1].read_text()
    filler.unlink()
    said = [line for line in log.splitlines() if "Error" in line or "full" in line]
    full = "disk is full" in log or "No space left" in log
    return full, f"exit {code}: {(said or ['(nothing)'])[-1][:200]}"


def read_only(home: lab.Home) -> tuple[bool, str]:
    port = lab.free_port()
    disk = home.path.parent
    subprocess.run(["mount", "-o", "remount,ro", str(disk)], check=True)
    try:
        done = subprocess.run(
            [
                *("timeout", "20", str(lab.install(lab.CURRENT)), "serve", "--no-open"),
                *("--port", str(port)),
            ],
            env=home.environment(), capture_output=True, text=True, check=False,
        )  # fmt: skip
    finally:
        subprocess.run(["mount", "-o", "remount,rw", str(disk)], check=True)
    said = [line for line in (done.stdout + done.stderr).splitlines() if "rror" in line]
    refused = "read-only" in (done.stdout + done.stderr).lower()
    return refused, f"exit {done.returncode}: {(said or ['(nothing)'])[-1][:200]}"


SQL = "sql"
FILE = "file"
POINTS = (
    Point("v0.2.0", "before migration 1", "start",
          {"kind": SQL, "match": r"^jobs\.db: BEGIN IMMEDIATE"}),
    Point("v0.3.0", "inside a middle migration's backfill", "start",
          {"kind": SQL, "match": r"UPDATE jobs SET (headline_resonance_scale|capture) =",
           "count": 9}),
    Point("v0.2.0", "after the last migration, before commit", "start",
          {"kind": SQL, "match": r"^jobs\.db: COMMIT"}),
    Point("v0.3.0", "right after the commit", "start",
          {"kind": SQL, "match": r"^jobs\.db: COMMIT", "next": True}),
    Point("v0.2.0", "while practice.db is created", "start",
          {"kind": SQL, "match": r"^practice\.db: CREATE TABLE tombstones"}),
    Point("v0.3.0", "halfway through importing practice files", "start",
          {"kind": SQL, "match": r"^practice\.db: INSERT OR IGNORE INTO records", "count": 120},
          practice_as_files),
    Point("v0.1.0", "history.json rewritten, no result yet", "rebuild",
          {"kind": FILE, "match": r"^rename .* .*web_result\.json$"}, opened_once),
    Point("v0.1.0", "halfway through web_result.json rewrites", "rebuild",
          {"kind": FILE, "match": r"^rename .* .*web_result\.json$", "count": 9}, opened_once),
    Point("v0.2.0", "between jobs.db and its -wal", "rebuild",
          {"kind": FILE, "match": r"^rename .*jobs\.db-wal .*jobs\.db-wal\.bak$"},
          old_server_killed_working("v0.2.0")),
    Point("v0.1.0", "halfway through indexing", "rebuild",
          {"kind": SQL, "match": r"^jobs\.db: \s*INSERT INTO jobs", "count": 9}, opened_once),
    Point("v0.4.0", "halfway through indexing", "rebuild",
          {"kind": SQL, "match": r"^jobs\.db: \s*INSERT INTO jobs", "count": 9}),
    Point("v0.2.0", "rebuilt, .bak not dropped", "rebuild",
          {"kind": FILE, "match": r"^remove .*jobs\.db\.bak$"}),
    Point("v0.1.0", "before history.json is retired", "rebuild",
          {"kind": FILE, "match": r"^rename .*history\.json\.retired$"}, opened_once),
    Point("v0.2.0", "disk full during the migration", "start", trouble=disk_full),
    Point("v0.3.0", "read-only folder", "start", trouble=read_only),
    Point("v0.1.0", "old server killed with work in its queue", "rebuild",
          prepare=old_server_killed_working("v0.1.0")),
    Point("v0.2.0", "old server killed with work in its queue", "start",
          prepare=old_server_killed_working("v0.2.0")),
    Point("v0.3.0", "old server killed with work in its queue", "start",
          prepare=old_server_killed_working("v0.3.0")),
)  # fmt: skip


@contextlib.contextmanager
def small_disk(path: Path, needed: bool) -> Iterator[Path]:
    """A disk of its own, so filling it or making it read-only touches nothing else."""
    if not needed:
        yield path
        return
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["mount", "-t", "tmpfs", "-o", "size=64m", "none", str(path)], check=True)
    try:
        yield path / "home"
    finally:
        subprocess.run(["umount", "-l", str(path)], check=True)


def dated_by_the_upgrade(
    old: lab.Library, expected: lab.Library, after: lab.Library, begun: float
) -> None:
    """A release that kept no date for the goal gets one at the new app's first start, so two
    upgrades differ by the seconds between them. Any date from outside this run still counts."""
    date = after.config.get("goal_set_at")
    if old.config.get("goal_set_at") is None and date and begun <= date <= time.time():
        after.config["goal_set_at"] = expected.config.get("goal_set_at")


def try_point(point: Point) -> Outcome:
    begun = time.time()
    seeded = rehearse.library_of(point.release, RECORDINGS)
    name = f"{point.release} {point.name}"
    with small_disk(folder(name), point.trouble is not None) as place:
        home = seeded.copy(place)
        if point.prepare:
            point.prepare(home)
        # The old release and an upgrade nobody interrupts both start from the same folders.
        with lab.serving(lab.install(point.release), home.copy(folder(name + " old"))) as server:
            old = lab.read_library(server)
        smooth = home.copy(folder(name + " smooth"))
        if point.during == "rebuild" and (first := rebuild(smooth)).returncode:
            raise RuntimeError(f"the uninterrupted rebuild failed: {first.stderr[-300:]}")
        expected = rehearse.read(lab.CURRENT, smooth)
        if point.stop:
            interrupted, where = kill(point, home)
        elif point.trouble:
            interrupted, where = point.trouble(home)
        else:
            interrupted, where = True, "SIGKILL to the old server"
        start_only = ""
        hidden = False  # v0.1.0 recordings always need the command; later ones never should.
        second = "started"
        if point.during == "rebuild":
            alone = home.copy(folder(name + " start only"))
            seen = rehearse.read(lab.CURRENT, alone)
            start_only = f"{len(seen.recordings)} of {len(expected.recordings)} recordings"
            hidden = len(seen.recordings) < len(expected.recordings) and point.release != "v0.1.0"
            again = rebuild(alone)
            repaired = rehearse.read(lab.CURRENT, alone)
            dated_by_the_upgrade(old, expected, repaired, begun)
            late = lab.differences(expected, repaired)
            hidden = hidden or bool(late) or again.returncode != 0
            start_only += f", then rebuild (exit {again.returncode}): {len(late)} differences"
            done = rebuild(home)
            second = (
                f"rebuild exit {done.returncode}: "
                + " / ".join((done.stdout + done.stderr).split("\n"))[:400]
            )
        after = rehearse.read(lab.CURRENT, home)
        dated_by_the_upgrade(old, expected, after, begun)
        known = lab.differences(old, expected)
        return Outcome(
            point, interrupted, where, second,
            lab.differences(expected, after),
            [change for change in lab.differences(old, after) if change not in known],
            start_only, hidden, known,
        )  # fmt: skip


def attempt(point: Point) -> Outcome:
    try:
        return try_point(point)
    except Exception as error:  # noqa: BLE001 - one point's failure must not hide the others.
        problem = f"the rehearsal stopped: {type(error).__name__}: {error}"
        return Outcome(point, False, "", "", [problem], [])


def main() -> int:
    wanted = " ".join(sys.argv[1:])
    points = [p for p in POINTS if wanted in f"{p.release} {p.name}"]
    started = time.monotonic()
    failed = 0
    with ThreadPoolExecutor(3) as pool:
        for outcome in pool.map(attempt, points):
            point = outcome.point
            recovered = not outcome.differences and not outcome.from_old
            gone = [line for line in outcome.smooth if "lost: " in line]
            failed += bool(gone) or not (recovered and outcome.interrupted and not outcome.hidden)
            print(
                f"{point.release} {point.name}: "
                f"interrupted {'yes' if outcome.interrupted else 'NO'}, "
                f"recovered {'yes' if recovered else 'NO'}, {len(outcome.differences)} differences",
                flush=True,
            )
            print(f"    stopped at: {' '.join(outcome.where.split())[:160]}")
            print(f"    second try: {outcome.second}")
            if outcome.start_only:
                warning = "HIDDEN: " if outcome.hidden else ""
                print(
                    f"    {warning}app started without repeating the rebuild: {outcome.start_only}"
                )
            for line in lab.summarize(outcome.differences + outcome.from_old, 8):
                print(f"    - {line}")
            for line in lab.summarize(outcome.smooth, 8):
                print(f"    also without an interruption: {line}")
    print(f"{len(points) - failed} of {len(points)} recovered; {time.monotonic() - started:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
