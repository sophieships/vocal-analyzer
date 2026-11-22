"""The slot deploy and the nightly backup scripts, run for real against git repos in tmp_path.

``systemctl``, ``make``, ``curl``, ``node``, ``uname`` and ``sleep`` are stubs first on PATH
that append each call to a log and answer from files in a state folder; the slots' own
``scripts/install_service.sh`` is a stub that records which slot it ran in and points the
fake systemd unit there.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t",
    "GIT_AUTHOR_EMAIL": "t@example.invalid",
    "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid",
}

STUBS = {
    "uname": "echo Linux",
    "node": "echo v24.11.0",
    "sleep": "exit 0",
    "systemctl": """echo "systemctl $*" >> "$CALLS"
case "$*" in
  *--value*) cat "$STATE/workdir" ;;
esac""",
    "make": """echo "make $*" >> "$CALLS"
dir="$2"
if grep -qx "$(basename "$dir")" "$STATE/build_fail" 2>/dev/null; then exit 2; fi
mkdir -p "$dir/.venv/bin"
cp "$STATE/python" "$dir/.venv/bin/python\"""",
    "curl": """out=/dev/null
while [ $# -gt 0 ]; do
  case "$1" in -o) out="$2"; shift ;; http*) url="$1" ;; esac
  shift
done
echo "curl $url" >> "$CALLS"
if [ -e "$STATE/curl_fail" ]; then printf 'half' > "$out"; exit 22; fi
if grep -qx "$(basename "$(cat "$STATE/workdir")")" "$STATE/unhealthy" 2>/dev/null; then exit 7; fi
printf 'backup-bytes' > "$out\"""",
}

# The slots' installer: record the slot, point the unit at it, and let slot-b's
# build write to the data root the way a migration would.
INSTALL_STUB = """#!/bin/sh
slot="$(git rev-parse --show-toplevel)"
echo "install $(basename "$slot")" >> "$CALLS"
printf '%s' "$slot" > "$STATE/workdir"
if [ "$(basename "$slot")" = slot-b ]; then echo migrated > "$VOCAL_ANALYZER_DATA_DIR/marker"; fi
"""


def write_exe(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(0o755)


def git(*args: str, cwd: Path) -> str:
    env = {**os.environ, **GIT_ENV}
    return subprocess.run(
        ["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True
    ).stdout.strip()


@dataclass
class Host:
    tmp: Path
    services: Path
    state: Path
    calls: Path
    data: Path
    config: Path
    backups: Path
    env: dict[str, str]
    first: str
    second: str

    def slot(self, name: str) -> Path:
        return self.services / name

    def deploy(self, *args: str) -> subprocess.CompletedProcess[str]:
        script = self.slot("slot-a") / "scripts/deploy_service.sh"
        return subprocess.run(
            ["bash", str(script), *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def call_lines(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def log_results(self) -> list[str]:
        lines = (self.services / "deploys.log").read_text().splitlines()
        return [line.split(" ", 1)[1] for line in lines]


def make_host(tmp_path: Path) -> Host:
    """A bare origin with two commits on main and slot-a checked out at the first."""
    seed = tmp_path / "seed"
    (seed / "scripts").mkdir(parents=True)
    for name in ("deploy_service.sh", "backup_service.sh", "service_roots.py"):
        shutil.copy(ROOT / "scripts" / name, seed / "scripts" / name)
    write_exe(seed / "scripts/install_service.sh", INSTALL_STUB)
    (seed / ".gitignore").write_text(".venv/\n")
    git("init", "--quiet", "-b", "main", cwd=seed)
    git("add", ".", cwd=seed)
    git("commit", "--quiet", "-m", "one", cwd=seed)
    first = git("rev-parse", "HEAD", cwd=seed)
    (seed / "CHANGE").write_text("two\n")
    git("add", ".", cwd=seed)
    git("commit", "--quiet", "-m", "two", cwd=seed)
    second = git("rev-parse", "HEAD", cwd=seed)
    origin = tmp_path / "origin.git"
    git("clone", "--quiet", "--bare", str(seed), str(origin), cwd=tmp_path)

    services = (tmp_path / "services").resolve()
    services.mkdir()
    slot_a = services / "slot-a"
    git("clone", "--quiet", str(origin), str(slot_a), cwd=tmp_path)
    git("checkout", "--quiet", "--detach", first, cwd=slot_a)

    state = tmp_path / "state"
    state.mkdir()
    write_exe(state / "python", f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    write_exe(slot_a / ".venv/bin/python", (state / "python").read_text())
    (state / "workdir").write_text(str(slot_a))
    stubs = tmp_path / "bin"
    for name, body in STUBS.items():
        write_exe(stubs / name, "#!/bin/sh\n" + body + "\n")

    home = tmp_path / "home"
    data = (home / "data/vocal-analyzer").resolve()
    config = (home / "config/vocal-analyzer").resolve()
    data.mkdir(parents=True)
    config.mkdir(parents=True)
    (data / "marker").write_text("before\n")
    (config / "config.toml").write_text("goal = 'x'\n")
    env = {
        "HOME": str(home),
        "PATH": f"{stubs}:{os.environ['PATH']}",
        "CALLS": str(tmp_path / "calls.log"),
        "STATE": str(state),
        "VOCAL_ANALYZER_DATA_DIR": str(data),
        "VOCAL_ANALYZER_CONFIG_DIR": str(config),
    }
    return Host(
        tmp=tmp_path,
        services=services,
        state=state,
        calls=tmp_path / "calls.log",
        data=data,
        config=config,
        backups=data.parent / "vocal-analyzer-backups",
        env=env,
        first=first,
        second=second,
    )


def test_noop_when_target_is_live_and_healthy(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    git("checkout", "--quiet", "--detach", host.second, cwd=host.slot("slot-a"))
    (host.services / "current").symlink_to("slot-a")

    result = host.deploy()

    assert result.returncode == 0, result.stderr
    assert host.log_results() == [f"{host.second} -> {host.second} already-deployed"]
    assert not [c for c in host.call_lines() if c.startswith(("make", "systemctl --user stop"))]
    assert not (host.services / "slot-b").exists()


def test_build_failure_never_stops_the_service(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    (host.state / "build_fail").write_text("slot-b\n")

    result = host.deploy()

    assert result.returncode == 1
    assert host.log_results() == [f"{host.first} -> {host.second} build-failed"]
    calls = host.call_lines()
    assert f"make -C {host.services}/slot-b sync web-install web-build" in calls
    assert "systemctl --user stop vocal-analyzer.service" not in calls
    assert not [c for c in calls if c.startswith("install")]
    assert (host.state / "workdir").read_text() == str(host.services / "slot-a")
    assert not host.backups.exists()


def test_deploy_switches_slots_and_converges_on_rerun(tmp_path: Path) -> None:
    host = make_host(tmp_path)

    result = host.deploy()

    assert result.returncode == 0, result.stderr
    assert os.readlink(host.services / "current") == "slot-b"
    assert git("rev-parse", "HEAD", cwd=host.slot("slot-b")) == host.second
    calls = host.call_lines()
    stop = calls.index("systemctl --user stop vocal-analyzer.service")
    assert calls.index("install slot-b") > stop
    snapshot = host.backups / "pre-deploy"
    (taken,) = list(snapshot.iterdir())
    assert taken.name.endswith(f"-{host.first[:7]}")
    assert (taken / "data/marker").read_text() == "before\n"
    assert (taken / "config/config.toml").read_text() == "goal = 'x'\n"

    again = host.deploy()

    assert again.returncode == 0, again.stderr
    assert host.log_results() == [
        f"{host.first} -> {host.second} ok",
        f"{host.second} -> {host.second} already-deployed",
    ]
    assert len(list(snapshot.iterdir())) == 1


def test_snapshot_retention_keeps_the_newest_two(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    pre = host.backups / "pre-deploy"
    for name in ("20200101T000000Z-aaaaaaa", "20200102T000000Z-bbbbbbb"):
        (pre / name / "data").mkdir(parents=True)
    (host.backups / "nightly").mkdir()
    (host.backups / "nightly/keep.vab").write_text("x")

    result = host.deploy()

    assert result.returncode == 0, result.stderr
    names = sorted(p.name for p in pre.iterdir())
    assert len(names) == 2
    assert names[0] == "20200102T000000Z-bbbbbbb"
    assert names[1].endswith(f"-{host.first[:7]}")
    assert (host.backups / "nightly/keep.vab").read_text() == "x"


def test_failed_verify_restores_the_snapshot_and_the_old_slot(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    (host.state / "unhealthy").write_text("slot-b\n")

    result = host.deploy()

    assert result.returncode == 1
    assert host.log_results() == [f"{host.first} -> {host.second} rolled-back"]
    installs = [c for c in host.call_lines() if c.startswith("install")]
    assert installs == ["install slot-b", "install slot-a"]
    assert (host.state / "workdir").read_text() == str(host.services / "slot-a")
    assert (host.data / "marker").read_text() == "before\n"
    (failed,) = host.data.parent.glob("vocal-analyzer.failed-*")
    assert (failed / "marker").read_text() == "migrated\n"
    assert (host.config / "config.toml").read_text() == "goal = 'x'\n"
    assert len(list(host.config.parent.glob("vocal-analyzer.failed-*"))) == 1
    assert not (host.services / "current").exists()


def test_failed_rollback_exits_2_and_names_the_snapshot(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    (host.state / "unhealthy").write_text("slot-a\nslot-b\n")

    result = host.deploy()

    assert result.returncode == 2
    assert host.log_results() == [f"{host.first} -> {host.second} rollback-failed"]
    assert f"Snapshot: {host.backups}/pre-deploy/" in result.stderr


def test_a_held_lock_refuses_to_deploy(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    (host.services / ".deploy.lock").mkdir()

    result = host.deploy()

    assert result.returncode == 1
    assert ".deploy.lock" in result.stderr
    assert host.call_lines() == []
    assert (host.services / ".deploy.lock").is_dir()


def run_backup(host: Host, *args: str, keep: str = "2") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(host.slot("slot-a") / "scripts/backup_service.sh"), *args],
        env={**host.env, "VOCAL_BACKUP_KEEP": keep},
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_backup_keeps_the_newest_n(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    nightly = host.backups / "nightly"
    nightly.mkdir(parents=True)
    for stamp in ("20200101T000000Z", "20200102T000000Z", "20200103T000000Z"):
        (nightly / f"vocal-analyzer-{stamp}.vab").write_text("old")
    (nightly / "notes.txt").write_text("mine")

    result = run_backup(host)

    assert result.returncode == 0, result.stderr
    assert "curl http://127.0.0.1:8642/api/v1/backup" in host.call_lines()
    names = sorted(p.name for p in nightly.iterdir())
    assert len(names) == 3
    assert names[0] == "notes.txt"
    assert names[1] == "vocal-analyzer-20200103T000000Z.vab"
    assert (nightly / names[2]).read_text() == "backup-bytes"


def test_failed_backup_leaves_no_partial_file(tmp_path: Path) -> None:
    host = make_host(tmp_path)
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "vocal-analyzer-20200101T000000Z.vab").write_text("old")
    (host.state / "curl_fail").touch()

    result = run_backup(host, str(dest))

    assert result.returncode == 1
    assert [p.name for p in dest.iterdir()] == ["vocal-analyzer-20200101T000000Z.vab"]
