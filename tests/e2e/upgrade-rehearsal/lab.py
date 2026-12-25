"""Shared parts of the installed-app upgrade rehearsal (README.md).

Installs each release from its Git tag into its own virtual environment, runs it as
a separate process on private data and config folders, and reads a library back
through whichever API that release has. Uses only the standard library, so the
rehearsal never imports the code it checks.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
RELEASES = ("v0.1.0", "v0.2.0", "v0.3.0", "v0.4.0")
CURRENT = "current"
FAKETIME = Path("/usr/lib/x86_64-linux-gnu/faketime/libfaketimeMT.so.1")


# Two threads that need the same release must not install or seed it twice.
INSTALLING = threading.Lock()
SEEDING = {version: threading.Lock() for version in RELEASES}


def lab_folder() -> Path:
    """Where the releases are installed and kept between runs."""
    default = Path(os.environ.get("TMPDIR", "/tmp")) / "upgrade-rehearsal"
    return Path(os.environ.get("UPGRADE_REHEARSAL_DIR", default))


def install(version: str) -> Path:
    """Install a release (or this checkout's last commit) and return its ``vocal-analyzer``."""
    with INSTALLING:
        return _install(version)


def _install(version: str) -> Path:
    lab = lab_folder()
    program = lab / "venv" / version / "bin" / "vocal-analyzer"
    revision = _git("rev-parse", "HEAD" if version == CURRENT else f"{version}^{{commit}}")
    stamp = lab / "venv" / version / "revision.txt"
    if program.exists() and stamp.exists() and stamp.read_text() == revision:
        return program
    source = lab / "source" / version
    if source.exists():
        _git("worktree", "remove", "--force", str(source))
    source.parent.mkdir(parents=True, exist_ok=True)
    _git("worktree", "add", "--force", "--detach", str(source), revision)
    if (source / "package.json").exists():
        _run(["npm", "ci", "--no-audit", "--no-fund"], source)
        _run(["npm", "run", "build"], source)
    venv = lab / "venv" / version
    _run(["uv", "venv", "--clear", str(venv)], source)
    _run(["uv", "pip", "install", "--python", str(venv / "bin" / "python"), ".[web]"], source)
    stamp.write_text(revision)
    return program


def _run(command: list[str], cwd: Path) -> None:
    done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, check=False)
    if done.returncode:
        raise RuntimeError(
            f"{' '.join(command)} failed:\n{done.stdout[-2000:]}{done.stderr[-2000:]}"
        )


def _git(*arguments: str) -> str:
    return subprocess.run(
        ["git", *arguments], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()


@dataclass
class Home:
    """One person's folders. v0.1.0 and v0.2.0 only know the XDG locations, so the
    overrides later releases read name the same two folders."""

    path: Path

    @property
    def data(self) -> Path:
        return self.path / "share" / "vocal-analyzer"

    @property
    def config(self) -> Path:
        return self.path / "config" / "vocal-analyzer"

    @property
    def clock(self) -> Path:
        return self.path / "clock"

    def environment(self) -> dict[str, str]:
        self.path.mkdir(parents=True, exist_ok=True)
        keep = {
            k: v for k, v in os.environ.items() if not k.startswith(("VOCAL_", "XDG_", "PYTHON"))
        }
        environment = {
            **keep,
            "HOME": str(self.path),
            "XDG_DATA_HOME": str(self.path / "share"),
            "XDG_CONFIG_HOME": str(self.path / "config"),
            "XDG_CACHE_HOME": str(self.path / "cache"),
            "VOCAL_ANALYZER_DATA_DIR": str(self.data),
            "VOCAL_ANALYZER_CONFIG_DIR": str(self.config),
        }
        if self.clock.exists():
            environment |= {
                "LD_PRELOAD": str(FAKETIME),
                "FAKETIME_TIMESTAMP_FILE": str(self.clock),
                "FAKETIME_NO_CACHE": "1",
                "FAKETIME_DONT_FAKE_MONOTONIC": "1",
                "DONT_FAKE_MONOTONIC": "1",
                "NO_FAKE_STAT": "1",
            }
        return environment

    def days_ago(self, days: float) -> None:
        """Move the clock of every process started with this home."""
        if not FAKETIME.exists():
            raise RuntimeError("Dates spread over a year need libfaketime (README.md)")
        self.path.mkdir(parents=True, exist_ok=True)
        staged = self.clock.with_suffix(".new")
        staged.write_text(f"-{round(days * 86400)}\n")
        staged.replace(self.clock)

    def today(self) -> None:
        self.clock.unlink(missing_ok=True)

    def copy(self, to: Path) -> Home:
        """A second person with the same library, as a folder backup would restore it."""
        if to.exists():
            shutil.rmtree(to)
        shutil.copytree(self.path, to, symlinks=True)
        return Home(to)


@dataclass
class Answer:
    status: int
    body: bytes
    headers: Any = None

    def json(self) -> Any:
        return json.loads(self.body)


@dataclass
class Server:
    process: subprocess.Popen[bytes]
    origin: str
    log: Path
    prefix: str = "/api/v1"

    def call(
        self,
        method: str,
        path: str,
        body: Any = None,
        files: dict[str, tuple[str, bytes]] | None = None,
    ) -> Answer:
        headers = {"Origin": self.origin}
        data: bytes | None = None
        if files is not None:
            boundary = uuid.uuid4().hex
            parts = []
            for name, value in (body or {}).items():
                parts.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
                    f"{value}\r\n".encode()
                )
            for name, (filename, content) in files.items():
                parts.append(
                    f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; '
                    f'filename="{filename}"\r\n'
                    "Content-Type: application/octet-stream\r\n\r\n".encode()
                    + content
                    + b"\r\n"
                )
            data = b"".join(parts) + f"--{boundary}--\r\n".encode()
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        elif body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.origin + self.prefix + path, data=data, headers=headers, method=method
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=180) as reply:
                return Answer(reply.status, reply.read(), reply.headers)
        except urllib.error.HTTPError as error:
            return Answer(error.code, error.read(), error.headers)

    def stop(self, how: int = signal.SIGTERM) -> None:
        if self.process.poll() is None:
            self.process.send_signal(how)
            try:
                self.process.wait(20)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def start(
    program: Path, home: Home, *, wait: bool = True, extra: dict[str, str] | None = None
) -> Server:
    port = free_port()
    log = home.path / f"server-{port}.log"
    home.path.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as output:
        process = subprocess.Popen(
            [str(program), "serve", "--host", "127.0.0.1", "--port", str(port), "--no-open"],
            env={**home.environment(), **(extra or {})},
            cwd=home.path,
            stdout=output,
            stderr=subprocess.STDOUT,
        )
    server = Server(process, f"http://127.0.0.1:{port}", log)
    if wait:
        until_ready(server)
    return server


def until_ready(server: Server, seconds: float = 40) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if server.process.poll() is not None:
            raise RuntimeError(f"The server exited:\n{server.log.read_text()[-3000:]}")
        for prefix in ("/api/v1", "/api"):  # v0.1.0 had no version in its paths.
            server.prefix = prefix
            with contextlib.suppress(OSError):
                if server.call("GET", "/health").status == 200:
                    return
        time.sleep(0.1)
    server.stop()
    raise RuntimeError(f"The server did not answer:\n{server.log.read_text()[-3000:]}")


@contextlib.contextmanager
def serving(program: Path, home: Home) -> Iterator[Server]:
    server = start(program, home)
    try:
        yield server
    finally:
        server.stop()


def cli(program: Path, home: Home, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(program), *arguments],
        env=home.environment(),
        cwd=home.path,
        capture_output=True,
        text=True,
        check=False,
    )


def voice(take: int) -> bytes:
    """The public CMU ARCTIC clip at a pitch and length of its own for each take, so no two
    recordings share bytes or numbers. Only the sample rate in the header changes."""
    with wave.open(str(ROOT / "spikes/fixtures/cmu-slt-a0001.wav")) as clip:
        settings, frames = clip.getparams(), clip.readframes(clip.getnframes())
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setparams(settings._replace(framerate=settings.framerate - 2_000 + take * 7 % 4_001))
        writer.writeframes(frames)
    return output.getvalue()


@dataclass
class Library:
    """What a person can see: every recording, take, setting and goal, by id."""

    recordings: dict[str, dict[str, Any]] = field(default_factory=dict)
    practice: dict[str, dict[str, Any]] = field(default_factory=dict)
    deleted_practice: list[str] = field(default_factory=list)
    config: dict[str, Any] = field(default_factory=dict)
    preferences: dict[str, Any] = field(default_factory=dict)
    references: list[dict[str, Any]] = field(default_factory=list)
    stored: dict[str, Any] = field(default_factory=dict)
    unreadable: dict[str, str] = field(default_factory=dict)


def read_library(server: Server) -> Library:
    library = Library()
    cursor = None
    rows: list[dict[str, Any]] = []
    while True:
        path = "/sessions?limit=200" + (f"&cursor={cursor}" if cursor else "")
        page = server.call("GET", path)
        if page.status != 200:
            library.unreadable["sessions"] = f"{page.status} {page.body[:300]!r}"
            break
        body = page.json()
        rows += body if isinstance(body, list) else body["items"]
        cursor = None if isinstance(body, list) else body.get("next_cursor")
        if not cursor:
            break
    for row in rows:
        detail = server.call("GET", f"/sessions/{row['id']}")
        audio = server.call("GET", f"/sessions/{row['id']}/audio")
        entry: dict[str, Any] = {key: row.get(key) for key in ("label", "timestamp", "filename")}
        entry["audio"] = (
            hashlib.sha256(audio.body).hexdigest()
            if audio.status == 200
            else f"status {audio.status}"
        )
        if detail.status == 200:
            shown = detail.json()
            result = shown.get("result") or {}
            entry["edited_transcript"] = shown.get("edited_transcript")
            entry["analysis"] = result.get("analysis")
            entry["metrics"] = {
                metric["key"]: metric.get("value")
                for metric in result.get("metrics") or []
                if isinstance(metric, dict) and "key" in metric
            }
            entry["transcript"] = result.get("transcript")
        else:
            entry["detail"] = f"status {detail.status} {detail.body[:200]!r}"
        library.recordings[row["id"]] = entry
    for name in ("config", "preferences"):
        answer = server.call("GET", f"/{name}")
        if answer.status == 200:
            setattr(library, name, answer.json())
        elif answer.status != 404:
            library.unreadable[name] = f"{answer.status} {answer.body[:300]!r}"
    practice = server.call("GET", "/practice-records")
    if practice.status == 200:
        body = practice.json()
        library.practice = {row["id"]: row for row in body["items"]}
        library.deleted_practice = sorted(body.get("deleted_ids") or [])
    elif practice.status != 404:
        library.unreadable["practice"] = f"{practice.status} {practice.body[:300]!r}"
    for path in ("/references", "/speaker-references"):
        answer = server.call("GET", path)
        if answer.status == 200:
            body = answer.json()
            library.references = body["references"] if isinstance(body, dict) else body
            break
    return library


def stored(home: Home) -> dict[str, Any]:
    """What a release keeps but no address shows: repeat links, failed jobs, deletions, voices."""
    kept: dict[str, Any] = {
        "voices": {
            path.stem: json.loads(path.read_text())
            for path in (home.data / "enrollments").glob("*.json")
        }
    }
    database = home.data / "jobs.db"
    if not database.exists():  # v0.1.0 had none.
        return kept
    with contextlib.closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as connection:
        connection.row_factory = sqlite3.Row
        jobs = [dict(row) for row in connection.execute("SELECT * FROM jobs")]
        kept["jobs"] = {
            row["id"]: {key: row.get(key) for key in ("status", "error_code", "rerun_of")}
            for row in jobs
        }
        with contextlib.suppress(sqlite3.OperationalError):  # v0.2.0 kept no deletions.
            rows = connection.execute("SELECT id, deleted_at FROM deleted_jobs")
            kept["deleted recordings"] = {row["id"]: row["deleted_at"] for row in rows}
    return kept


SETTINGS = (
    "whisper_model",
    "whisper_backend",
    "goal_profile",
    "goal_profile_chosen",
    "goal_set_at",
    "show_classification",
)


def differences(before: Library, after: Library) -> list[str]:
    """Every way ``after`` shows less than, or something other than, ``before``."""
    found = [f"unreadable: {name}: {why}" for name, why in after.unreadable.items()]
    found += [f"unreadable before: {name}: {why}" for name, why in before.unreadable.items()]
    lost = sorted(set(before.recordings) - set(after.recordings))
    if lost:
        found.append(f"recordings lost: {len(lost)} of {len(before.recordings)}: {lost[:3]}")
    gained = sorted(set(after.recordings) - set(before.recordings))
    if gained:
        found.append(f"recordings appeared: {len(gained)}: {gained[:3]}")
    for name in before.recordings.keys() & after.recordings.keys():
        found += _changes(f"recording {name}", before.recordings[name], after.recordings[name])
    lost = sorted(set(before.practice) - set(after.practice))
    if lost:
        found.append(f"practice takes lost: {len(lost)} of {len(before.practice)}: {lost[:3]}")
    gained = sorted(set(after.practice) - set(before.practice))
    if gained:
        found.append(f"practice takes appeared: {len(gained)}: {gained[:3]}")
    for name in before.practice.keys() & after.practice.keys():
        found += _changes(f"practice {name}", before.practice[name], after.practice[name])
    if missing := sorted(set(before.deleted_practice) - set(after.deleted_practice)):
        found.append(f"deleted takes forgotten: {missing}")
    for key in SETTINGS:
        if key in before.config and before.config[key] != after.config.get(key):
            found.append(f"config {key}: {before.config[key]!r} -> {after.config.get(key)!r}")
    settings = before.config.get("analysis_settings")
    if isinstance(settings, dict):
        found += _changes("analysis setting", settings, after.config.get("analysis_settings") or {})
    found += _changes("preference", before.preferences, after.preferences)
    found += _changes("stored", before.stored, after.stored)
    old = {row["name"]: row for row in before.references}
    new = {row["name"]: row for row in after.references}
    for name, row in old.items():
        found += _changes(f"reference {name}", row, new.get(name) or {})
    return found


def _changes(what: str, before: Any, after: Any) -> list[str]:
    """Values ``before`` holds that ``after`` lacks or states differently. Additions are fine."""
    if isinstance(before, dict) and isinstance(after, dict):
        found = []
        for key, value in before.items():
            if key not in after:
                if value not in (None, [], {}):
                    found.append(f"{what}.{key}: {_short(value)} -> missing")
            else:
                found += _changes(f"{what}.{key}", value, after[key])
        return found
    if isinstance(before, list) and isinstance(after, list) and len(before) == len(after):
        return [
            change
            for index, pair in enumerate(zip(before, after, strict=True))
            for change in _changes(f"{what}[{index}]", *pair)
        ]
    return [] if before == after else [f"{what}: {_short(before)} -> {_short(after)}"]


def _short(value: Any) -> str:
    text = json.dumps(value, default=str)
    return text if len(text) < 90 else text[:87] + "..."


def summarize(changes: list[str], limit: int = 25) -> list[str]:
    """Group the same change across many recordings into one line with a count."""
    groups: dict[str, list[str]] = {}
    for change in changes:
        words = change.split(".", 1)
        kind = (
            words[1]
            if words[0].startswith(("recording ", "practice ")) and len(words) > 1
            else change
        )
        groups.setdefault(kind.split(":")[0], []).append(change)
    lines = [
        f"{len(rows)}x {rows[0]}" if len(rows) > 1 else rows[0]
        for rows in sorted(groups.values(), key=len, reverse=True)
    ]
    return lines[:limit] + ([f"... {len(lines) - limit} more kinds"] if len(lines) > limit else [])


def tables(database: Path) -> dict[str, int]:
    """Row counts and schema version of a SQLite file, for the report."""
    if not database.exists():
        return {}
    with contextlib.closing(sqlite3.connect(f"file:{database}?mode=ro", uri=True)) as connection:
        names = [
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        ]
        counts = {n: connection.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}
        counts["user_version"] = connection.execute("PRAGMA user_version").fetchone()[0]
    return counts
