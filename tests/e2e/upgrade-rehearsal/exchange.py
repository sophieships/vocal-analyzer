"""Move a seeded year between releases as a ``.vab`` backup and list what a person would
find lost, changed or unreadable (README.md).

    python3 tests/e2e/upgrade-rehearsal/exchange.py [--recordings 18]
        [--checkout DIR --browser current=RELEASE_DIR --browser v0.4.0=RELEASE_DIR]

With ``--browser``, each named assembled browser release also restores the installed year and
exports it for an installed app (exchange-browser.mjs, run from a checkout with node_modules).
Prints one line per move with its differences. Exits 1 when a move loses data the format
says it carries. What the format leaves out on purpose is printed as such, never hidden.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import lab
import rehearse
import seed

NOTHING = dict.fromkeys(
    ("sessions", "unfinished_analyses", "practice_records", "speaker_references"), 0
)
# A backup names deleted takes nowhere, so an empty library cannot know of them, and the
# settings a restore puts back (backup_config.py) do not include the transcription model.
LEFT_OUT = (
    "deleted takes forgotten",
    "config whisper_model",
    "config whisper_backend",
    "analysis setting.model:",  # The same two settings, repeated in the analysis defaults.
    "analysis setting.backend:",
)
OWN_TAKE = "00000000-0000-4000-8000-000000000001"


def ok(answer: lab.Answer) -> Any:
    if answer.status >= 300:
        raise RuntimeError(f"{answer.status}: {answer.body[:500]!r}")
    return answer.json()


def restore(server: lab.Server, backup: bytes, *, dry_run: bool = False) -> dict[str, Any]:
    path = "/backup/restore" + ("?dry_run=true" if dry_run else "")
    return dict(ok(server.call("POST", path, files={"file": ("year.vab", backup)})))


def export(server: lab.Server) -> bytes:
    answer = server.call("GET", "/backup")
    if answer.status != 200:
        raise RuntimeError(f"export: {answer.status} {answer.body[:500]!r}")
    return answer.body


def manifest(backup: bytes) -> dict[str, Any]:
    length = int.from_bytes(backup[8:12], "big")
    return dict(json.loads(json.loads(backup[12 : 12 + length])["body"]))


class Exchange:
    def __init__(self, recordings: int, work: Path) -> None:
        self.recordings, self.work = recordings, work

    def home(self, name: str) -> lab.Home:
        """An empty library."""
        return lab.Home(self.work / name)

    def source(self, version: str) -> tuple[lab.Library, bytes]:
        """A release's own year and the backup that release writes of it."""
        home = rehearse.library_of(version, self.recordings).copy(self.work / f"{version}-source")
        with lab.serving(lab.install(version), home) as server:
            if version != "v0.3.0":  # It had no reference take.
                self.pin(server)
            return lab.read_library(server), export(server)

    def upgraded(self, version: str) -> tuple[lab.Library, bytes]:
        """A release's year brought to the current version in place, then backed up."""
        home = rehearse.library_of(version, self.recordings).copy(self.work / f"{version}-upgraded")
        current = lab.install(lab.CURRENT)
        moved = lab.cli(current, home, "migrate", "--rebuild-index")
        if moved.returncode:
            raise RuntimeError(f"migrate: {moved.stdout[-500:]}{moved.stderr[-500:]}")
        with lab.serving(current, home) as server:
            self.pin(server)
            return lab.read_library(server), export(server)

    @staticmethod
    def pin(server: lab.Server) -> None:
        """Choose a reference take, which a backup has to carry by its recording's id."""
        oldest = min(
            ok(server.call("GET", "/sessions?limit=200"))["items"], key=lambda row: row["timestamp"]
        )
        pinned = {"reference_recordings": {seed.GOAL: oldest["id"]}}
        ok(server.call("PATCH", "/preferences", pinned))

    def into_empty(self, name: str, source: tuple[lab.Library, bytes], target: str) -> list[str]:
        """Restore into an empty library, then once more: the second must add nothing."""
        before, backup = source
        with lab.serving(lab.install(target), self.home(name)) as server:
            offered = restore(server, backup, dry_run=True)
            first = restore(server, backup)
            after = lab.read_library(server)
            again = restore(server, backup)
            twice = lab.read_library(server)
        found = lab.differences(before, after)
        if {**offered, "dry_run": False} != first:
            found.append(f"dry run said {offered} but the restore did {first}")
        if again["added"] != NOTHING or again["replaced"]:
            found.append(f"second restore added {again['added']} and replaced {again['replaced']}")
        if again["skipped"] != first["added"]:
            found.append(f"second restore skipped {again['skipped']}, first added {first['added']}")
        return found + [f"second restore: {line}" for line in lab.differences(after, twice)]

    def there_and_back(self, source: tuple[lab.Library, bytes], older: str) -> list[str]:
        """Into an older release and back: whether what it cannot show survives inside it."""
        before, backup = source
        with lab.serving(lab.install(older), self.home("back-older")) as server:
            restore(server, backup)
            returned = export(server)
        with lab.serving(lab.install(lab.CURRENT), self.home("back-newer")) as server:
            restore(server, returned)
            return lab.differences(before, lab.read_library(server))

    def through_browser(
        self, source: tuple[lab.Library, bytes], name: str, release: str, checkout: str
    ) -> list[str]:
        """Installed backup into a browser release, its own export into an empty installed app."""
        before, backup = source
        given, returned = (
            self.work / f"browser-{name}-in.vab",
            self.work / f"browser-{name}-out.vab",
        )
        given.write_bytes(backup)
        script = Path(__file__).with_name("exchange-browser.mjs")
        done = subprocess.run(
            ["node", str(script), checkout, release, str(given), str(returned)],
            capture_output=True,
            text=True,
            check=False,
            timeout=300,
        )
        said = done.stdout.strip()[:1500] + done.stderr[-600:]
        print(f"  browser {name}, {len(before.recordings)} recordings: {said}")
        if done.returncode:
            return [f"unreadable: the browser version did not finish the move ({done.returncode})"]
        return self.into_empty(f"browser-{name}", (before, returned.read_bytes()), lab.CURRENT)

    def after_deleting(self, source: tuple[lab.Library, bytes]) -> list[str]:
        """Restore, delete one of each kind, restore again: what someone deleted must stay so."""
        before, backup = source
        with lab.serving(lab.install(lab.CURRENT), self.home("deleted")) as server:
            restore(server, backup)
            gone = {
                "sessions": min(before.recordings),
                "practice-records": min(before.practice),
                "references": min(row["name"] for row in before.references),
            }
            for kind, name in gone.items():
                answer = server.call("DELETE", f"/{kind}/{name}")
                if answer.status >= 300:
                    raise RuntimeError(f"delete {kind}: {answer.status} {answer.body[:300]!r}")
            again = restore(server, backup)
        return [f"deleted, then restored again: {n} {k}" for k, n in again["added"].items() if n]

    def into_used(self, source: tuple[lab.Library, bytes]) -> list[str]:
        """Restore over a library with its own take, practice, goal date and preferences:
        its records must stay, every replaced setting must be named beforehand, and undo
        must leave the library as it was."""
        before, backup = source
        with lab.serving(lab.install(lab.CURRENT), self.home("used")) as server:
            ok(
                server.call(
                    "PUT",
                    "/config",
                    {"goal_profile": seed.GOAL, "pitch_floor": 70, "pitch_ceiling": 450},
                )
            )
            job = ok(
                server.call(
                    "POST", "/jobs", {"label": "mine"}, {"file": ("mine.wav", lab.voice(9_001))}
                )
            )
            seed._finished(server, f"/jobs/{job['job_id']}")
            mine = {
                "reference_recordings": {seed.GOAL: job["job_id"]},
                "target_overrides": {"pitch": {"low": 190.0, "high": 230.0, "anchor": 200.0}},
            }
            ok(server.call("PATCH", "/preferences", mine))
            take = {"record_id": OWN_TAKE, "duration_seconds": 9, "exercise": "hum"}
            ok(server.call("POST", "/practice-records", take))
            own = lab.read_library(server)
            offered = restore(server, backup, dry_run=True)
            unchanged = lab.differences(own, lab.read_library(server))
            found = [f"dry run changed: {line}" for line in unchanged]
            done = restore(server, backup)
            merged = lab.read_library(server)
            undone = ok(server.call("POST", "/backup/restore/undo"))
            back = lab.read_library(server)
        if offered["replaced"] != done["replaced"]:
            found.append(f"dry run named {offered['replaced']}, not {done['replaced']}")
        for kind in ("recordings", "practice"):
            here, there = getattr(own, kind), getattr(merged, kind)
            changed = [key for key in here if there.get(key) != here[key]]
            found += [f"own {kind} lost or changed: {key}" for key in changed]
            missing = [key for key in getattr(before, kind) if key not in there]
            found += [f"{kind} not restored: {len(missing)}"] if missing else []
        # A changed value the summary does not name is one the person was never told about.
        told = {name.split(".", 1)[1] for name in offered["replaced"]}
        untold = [
            key
            for key, value in own.preferences.items()
            if merged.preferences.get(key) != value and key not in told
        ]
        for key in lab.SETTINGS:
            name = "goal_profile" if key.startswith("goal_") else key
            if own.config.get(key) != merged.config.get(key) and name not in told:
                untold.append(key)
        found += [f"replaced without saying so: {untold}"] if untold else []
        found += [f"undo kept: {undone['kept']}"] if undone["kept"] else []
        print(f"  over a used library the dry run names: {', '.join(offered['replaced'])}")
        left = lab.differences(own, back) + lab.differences(back, own)
        return found + [f"after undo: {line}" for line in left]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recordings", type=int, default=18)
    parser.add_argument("--checkout", default=str(lab.ROOT), help="where node_modules is installed")
    parser.add_argument("--browser", action="append", default=[], metavar="NAME=RELEASE_DIR")
    parser.add_argument("--only-browser", action="store_true")
    chosen = parser.parse_args()
    started = time.monotonic()
    work = lab.lab_folder() / "work-exchange" / f"{time.time_ns()}"
    exchange = Exchange(chosen.recordings, work)
    with ThreadPoolExecutor(4) as pool:
        own = {v: pool.submit(exchange.source, v) for v in ("v0.3.0", "v0.4.0")}
        moved = {v: pool.submit(exchange.upgraded, v) for v in ("v0.1.0", "v0.2.0", "v0.4.0")}
        moves = {
            "v0.3.0 -> current": (own["v0.3.0"], lab.CURRENT),
            "v0.4.0 -> current": (own["v0.4.0"], lab.CURRENT),
            "current -> v0.4.0": (moved["v0.4.0"], "v0.4.0"),
            "current -> v0.3.0": (moved["v0.4.0"], "v0.3.0"),
            "current -> current": (moved["v0.4.0"], lab.CURRENT),
            "v0.1.0 upgraded -> current": (moved["v0.1.0"], lab.CURRENT),
            "v0.2.0 upgraded -> current": (moved["v0.2.0"], lab.CURRENT),
        }
        if chosen.only_browser:
            moves = {}
        for future in (*own.values(), *moved.values()):
            future.exception()  # Every source is ready before a move waits on one.
        results = {
            name: pool.submit(
                lambda n=name, s=source, t=target: exchange.into_empty(
                    n.replace(" ", ""), s.result(), t
                )
            )
            for name, (source, target) in moves.items()
        }
        if not chosen.only_browser:
            results["current -> v0.3.0 -> current"] = pool.submit(
                lambda: exchange.there_and_back(moved["v0.4.0"].result(), "v0.3.0")
            )
            results["v0.4.0 -> current, delete, restore"] = pool.submit(
                lambda: exchange.after_deleting(own["v0.4.0"].result())
            )
            results["v0.4.0 -> used current, undo"] = pool.submit(
                lambda: exchange.into_used(own["v0.4.0"].result())
            )
        for browser in chosen.browser:
            name, _, release = browser.partition("=")
            year = own.get(name, moved["v0.4.0"])
            results[f"installed {name} -> browser {name} -> current"] = pool.submit(
                lambda y=year, n=name, r=release: exchange.through_browser(
                    y.result(), n, r, chosen.checkout
                )
            )
        failed = 0
        for name, result in results.items():
            error = result.exception()  # One broken move must not hide the others.
            found = [f"did not finish: {error}"] if error else result.result()
            lost = [line for line in found if not line.startswith(LEFT_OUT)]
            by_design = [line for line in found if line.startswith(LEFT_OUT)]
            failed += bool(lost)
            print(f"{name}: {'LOST OR CHANGED' if lost else 'ok'}, {len(lost)} differences")
            for line in lab.summarize(lost):
                print(f"    - {line}")
            for line in lab.summarize(by_design):
                print(f"    (left out by design) {line}")
    seconds = time.monotonic() - started
    print(f"{seconds:.0f} s, {failed} of {len(results)} moves lost or changed data")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
