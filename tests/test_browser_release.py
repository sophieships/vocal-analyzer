"""The browser release script, run for real with GitHub, Cloudflare and git stubbed.

``gh``, ``npx``, ``curl``, ``git`` and ``sleep`` are stubs first on PATH that append each
call to a log and answer from files in a state folder. ``node`` runs the script's inline
JSON readers for real and records the origin checker's calls.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/browser_release.sh"
SHA = "1111111111111111111111111111111111111111"
PREVIEW = "https://browser-preview.vocal-analyzer-2by.pages.dev"
LIVE = "https://app.vocal-analyzer.com"

pytestmark = pytest.mark.requires_node

STUBS = {
    "sleep": "exit 0",
    "git": """case "$*" in
  "rev-parse --show-toplevel") echo "$STATE/repo" ;;
  "rev-parse origin/main") cat "$STATE/main" ;;
esac""",
    # A workflow's newest manual run is the file runs/<workflow>: "<id> <status> <conclusion>".
    "gh": """echo "gh $*" >> "$CALLS"
case "$1 $2" in
  "run list") cat "$STATE/runs/$4" 2>/dev/null || true ;;
  "workflow run")
    case "$3" in browser-runtime.yml) id=101 ;; *) id=202 ;; esac
    echo "$id in_progress " > "$STATE/runs/$3" ;;
  "run watch")
    if [ -e "$STATE/fail_$3" ]; then exit 1; fi
    for run in "$STATE"/runs/*; do
      case "$(cat "$run")" in "$3 "*) echo "$3 completed success" > "$run" ;; esac
    done ;;
  "run download")
    mkdir -p "$7"
    printf '{"applicationSourceRevision":"%s"}' "$(cat "$STATE/main")" > "$7/release.json" ;;
esac""",
    # A deployment makes its branch's origin serve the deployed commit.
    "npx": """echo "npx $*" >> "$CALLS"
while [ $# -gt 0 ]; do
  case "$1" in --branch) branch="$2" ;; --commit-hash) sha="$2" ;; esac
  shift
done
printf '%s' "$sha" > "$STATE/served_$branch\"""",
    "curl": """for arg in "$@"; do url="$arg"; done
case "$url" in
  https://browser-preview.*) branch=browser-preview ;;
  *) branch=main ;;
esac
[ -e "$STATE/served_$branch" ] || exit 22
printf '{"applicationSourceRevision":"%s"}' "$(cat "$STATE/served_$branch")\"""",
    "node": """case "$1" in
  -e) exec "$REAL_NODE" "$@" ;;
  *) echo "node $*" >> "$CALLS" ;;
esac""",
}


@dataclass
class Release:
    state: Path
    calls: Path
    kept: Path
    env: dict[str, str]

    def run(self, stage: str, **env: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(SCRIPT), stage],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=60,
        )

    def lines(self, prefix: str) -> list[str]:
        if not self.calls.exists():
            return []
        return [line for line in self.calls.read_text().splitlines() if line.startswith(prefix)]

    def set_run(self, workflow: str, run: str) -> None:
        (self.state / "runs" / workflow).write_text(run + "\n")


@pytest.fixture
def release(tmp_path: Path) -> Release:
    node = shutil.which("node")
    assert node is not None
    bin_dir = tmp_path / "bin"
    state = tmp_path / "state"
    for folder in (bin_dir, state / "runs", state / "repo"):
        folder.mkdir(parents=True)
    for name, body in STUBS.items():
        stub = bin_dir / name
        stub.write_text("#!/bin/sh\n" + body + "\n")
        stub.chmod(0o755)
    (state / "main").write_text(SHA + "\n")
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "STATE": str(state),
        "CALLS": str(tmp_path / "calls.log"),
        "REAL_NODE": node,
        "CLOUDFLARE_API_TOKEN": "token",
        "CLOUDFLARE_ACCOUNT_ID": "account",
        "BROWSER_RELEASE_DIR": str(tmp_path / "kept"),
    }
    return Release(state=state, calls=tmp_path / "calls.log", kept=tmp_path / "kept", env=env)


def test_package_builds_on_ci_keeps_the_package_and_deploys_the_preview(release: Release) -> None:
    result = release.run("package")

    assert result.returncode == 0, result.stderr
    assert release.lines("gh workflow run") == [
        "gh workflow run browser-runtime.yml --ref main",
        "gh workflow run browser-pages.yml --ref main -f package_purpose=release "
        f"-f runtime_run_id=101 -f live_origin={LIVE}",
    ]
    [download, proof] = release.lines("gh run download")
    assert download.startswith(f"gh run download 202 --name browser-pages-{SHA} --dir ")
    evidence = release.kept / f"{SHA}.evidence"
    assert proof == f"gh run download 202 --name browser-worker-evidence-{SHA} --dir {evidence}"
    assert (release.kept / SHA / "release.json").is_file()
    [deploy] = release.lines("npx")
    assert f"pages deploy {release.kept / SHA} " in deploy
    assert "--branch browser-preview " in deploy
    assert release.lines("node web/deploy/check.mjs") == [
        f"node web/deploy/check.mjs --dir {release.kept / SHA}"
        f" --evidence {evidence} --commit {SHA}",
        f"node web/deploy/check.mjs --url {PREVIEW} --evidence {evidence} --commit {SHA}",
    ]


def test_first_release_tells_the_package_workflow_no_release_is_live(release: Release) -> None:
    result = release.run("package", FIRST_RELEASE="1")

    assert result.returncode == 0, result.stderr
    [pages] = [line for line in release.lines("gh workflow run") if "browser-pages.yml" in line]
    assert pages.endswith("-f runtime_run_id=101 -f first_release=true")


def test_a_runtime_run_that_passed_for_the_commit_is_reused(release: Release) -> None:
    release.set_run("browser-runtime.yml", "77 completed success")

    result = release.run("package")

    assert result.returncode == 0, result.stderr
    assert release.lines("gh workflow run") == [
        "gh workflow run browser-pages.yml --ref main -f package_purpose=release "
        f"-f runtime_run_id=77 -f live_origin={LIVE}"
    ]


def test_a_failed_runtime_build_stops_before_packaging(release: Release) -> None:
    (release.state / "fail_101").touch()

    result = release.run("package")

    assert result.returncode == 1
    assert "browser-runtime.yml run 101 failed" in result.stderr
    assert release.lines("gh workflow run") == ["gh workflow run browser-runtime.yml --ref main"]
    assert release.lines("npx") == []


def test_running_package_again_starts_no_ci_run_and_deploys_the_kept_package(
    release: Release,
) -> None:
    assert release.run("package").returncode == 0
    release.calls.unlink()

    result = release.run("package")

    assert result.returncode == 0, result.stderr
    assert release.lines("gh") == []
    [deploy] = release.lines("npx")
    assert f"pages deploy {release.kept / SHA} " in deploy


def test_promote_publishes_the_commit_the_preview_serves(release: Release) -> None:
    assert release.run("package").returncode == 0
    # main has moved on since the preview was deployed.
    (release.state / "main").write_text("2" * 40 + "\n")
    release.calls.unlink()

    result = release.run("promote")

    assert result.returncode == 0, result.stderr
    [deploy] = release.lines("npx")
    assert f"pages deploy {release.kept / SHA} " in deploy
    assert "--branch main " in deploy
    assert f"--commit-hash {SHA} " in deploy
    proof = f"--evidence {release.kept / SHA}.evidence --commit {SHA}"
    assert release.lines("node web/deploy/check.mjs") == [
        f"node web/deploy/check.mjs --url {PREVIEW} {proof}",
        f"node web/deploy/check.mjs --dir {release.kept / SHA} {proof}",
        f"node web/deploy/check.mjs --url {LIVE} {proof}",
    ]


def test_promote_refuses_a_preview_whose_package_was_not_kept(release: Release) -> None:
    (release.state / "served_browser-preview").write_text(SHA)

    result = release.run("promote")

    assert result.returncode == 1
    assert f"No kept package for {SHA}" in result.stderr
    assert release.lines("npx") == []
