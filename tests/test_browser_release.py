"""The browser release script, run for real with GitHub, Cloudflare and git stubbed.

``gh``, ``npx``, ``curl``, ``git`` and ``sleep`` are stubs first on PATH that append each
call to a log and answer from files in a state folder. ``node`` runs the script's inline
JSON readers for real and records the origin checker's calls.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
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
    "osascript": 'for arg in "$@"; do message="$arg"; done; echo "notify $message" >> "$CALLS"',
    "sleep": 'echo "sleep $*" >> "$CALLS"',
    "make": """echo "make $*" >> "$CALLS"
[ ! -e "$STATE/fail_$1" ]""",
    "git": """case "$*" in
  "rev-parse --show-toplevel") echo "$STATE/repo" ;;
  "rev-parse origin/main") cat "$STATE/main" ;;
  "rev-parse HEAD") cat "$STATE/head" ;;
  "show-ref --verify "*) test -e "$STATE/local_tag" ;;
  "rev-parse refs/tags/"*) cat "$STATE/local_tag" ;;
  "ls-remote --tags "*)
    if [ -e "$STATE/remote_tag" ]; then
      echo "tag-object refs/tags/v0.4.0"
      echo "$(cat "$STATE/remote_tag") refs/tags/v0.4.0^{}"
    fi ;;
  "tag -a "*) echo "tag $3" >> "$CALLS"; echo "$4" > "$STATE/local_tag" ;;
  "push origin "*) echo "push $3" >> "$CALLS"; cp "$STATE/local_tag" "$STATE/remote_tag" ;;
esac""",
    # A workflow's newest manual run is the file runs/<workflow>: "<id> <status> <conclusion>".
    "gh": """echo "gh $*" >> "$CALLS"
case "$1 $2" in
  "api "*)
    if [ -e "$STATE/expired" ]; then exit 0; fi
    for name in browser-runtime browser-pages browser-worker-evidence; do
      echo "$name-$(cat "$STATE/head")"
    done ;;
  "run list") cat "$STATE/runs/$4" 2>/dev/null || true ;;
  "workflow run")
    case "$3" in browser-runtime.yml) id=101 ;; *) id=202 ;; esac
    echo "$id in_progress " > "$STATE/runs/$3" ;;
  "run watch")
    if [ -e "$STATE/fail_$3" ]; then exit 1; fi
    for run in "$STATE"/runs/*; do
      case "$(cat "$run")" in "$3 "*) echo "$3 completed success" > "$run" ;; esac
    done ;;
  "release create") test ! -e "$STATE/fail_create" || exit 1; touch "$STATE/released" ;;
  "release view") test -e "$STATE/released" || exit 1; echo https://example.org/release ;;
  "run download")
    mkdir -p "$7"
    echo inventory > "$7/delivery.json"
    echo shell > "$7/shell-manifest.json"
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
case "$url" in
  */delivery.json)
    if [ -e "$STATE/stale" ]; then rm "$STATE/stale"; echo old; else echo inventory; fi
    exit 0 ;;
  */shell-manifest.json) echo shell; exit 0 ;;
esac
printf '{"applicationSourceRevision":"%s"}' "$(cat "$STATE/served_$branch")\"""",
    "node": """case "$1" in
  -e) exec "$REAL_NODE" "$@" ;;
  tests/e2e/release-smoke.mjs)
    echo "smoke $4" >> "$CALLS"
    if [ "$4" = preview ] && [ -f "$STATE/move" ]; then echo moved > "$STATE/main"; fi
    [ ! -e "$STATE/fail_$4" ] ;;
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
    (state / "head").write_text(SHA + "\n")
    (state / "served_main").write_text("0" * 40)
    python = state / "repo/.venv/bin/python"
    python.parent.mkdir(parents=True)
    python.symlink_to(sys.executable)
    (state / "repo/pyproject.toml").write_text('[project]\nversion = "0.4.0"\n')
    (state / "notes.md").write_text("Release notes")
    env = {
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "HOME": str(tmp_path),
        "STATE": str(state),
        "CALLS": str(tmp_path / "calls.log"),
        "REAL_NODE": node,
        "RELEASE_SHA": SHA,
        "RELEASE_TAG": "v0.4.0",
        "RELEASE_NOTES": str(state / "notes.md"),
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
    assert proof.startswith(f"gh run download 202 --name browser-worker-evidence-{SHA} --dir ")
    assert (release.kept / SHA / "release.json").is_file()
    [deploy] = release.lines("npx")
    assert f"pages deploy {release.kept / SHA} " in deploy
    assert "--branch browser-preview " in deploy
    assert release.lines("node web/deploy/check.mjs")[-2:] == [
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


def test_running_package_again_rechecks_the_served_package_without_redeploying(
    release: Release,
) -> None:
    assert release.run("package").returncode == 0
    release.calls.unlink()

    result = release.run("package")

    assert result.returncode == 0, result.stderr
    assert release.lines("gh") == []
    assert release.lines("npx") == []
    assert release.lines(f"node web/deploy/check.mjs --url {PREVIEW}")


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


def test_waits_for_delivery_to_catch_up_without_redeploying(release: Release) -> None:
    (release.state / "stale").touch()
    result = release.run("package")
    assert result.returncode == 0, result.stderr
    assert len(release.lines("npx")) == 1
    assert release.lines("sleep 10") == ["sleep 10"]
    assert not (release.state / "stale").exists()


def test_publish_verifies_both_origins_before_tagging_and_resumes_once(release: Release) -> None:
    result = release.run("publish")
    assert result.returncode == 0, result.stderr
    calls = release.lines("")
    assert calls.index("smoke preview") < calls.index("smoke live") < calls.index("tag v0.4.0")
    assert "--branch main " in release.lines("npx")[1]
    assert (release.state / "remote_tag").read_text().strip() == SHA
    assert (release.state / "released").exists()
    assert release.lines("notify") == ["notify v0.4.0 is live on Pages and GitHub."]
    release.calls.unlink()
    again = release.run("publish")
    assert again.returncode == 0, again.stderr
    assert not release.lines("npx")
    assert not release.lines("gh workflow run")
    assert not release.lines("push")
    assert not release.lines("gh release create")


@pytest.mark.parametrize(
    ("failure", "deployments"),
    [
        ("browser-release-notes", 0),
        ("browser-release-checks", 0),
        ("preview", 1),
        ("web-e2e-runtime", 1),
        ("live", 2),
    ],
)
def test_failed_gate_stops_publication(release: Release, failure: str, deployments: int) -> None:
    (release.state / f"fail_{failure}").touch()
    result = release.run("publish")
    assert result.returncode != 0
    assert len(release.lines("npx")) == deployments
    assert not release.lines("tag")
    assert not release.lines("gh release create")
    assert "Stopped at" in result.stderr
    assert len(release.lines("notify Stopped at")) == 1


def test_moved_main_after_preview_blocks_promotion(release: Release) -> None:
    (release.state / "move").touch()
    result = release.run("publish")
    assert result.returncode != 0
    assert len(release.lines("npx")) == 1
    assert not release.lines("tag")


@pytest.mark.parametrize("setting", ["RELEASE_SHA", "RELEASE_TAG", "RELEASE_NOTES"])
def test_missing_approval_never_dispatches_or_deploys(release: Release, setting: str) -> None:
    result = release.run("publish", **{setting: ""})
    assert result.returncode != 0
    assert not release.lines("gh")
    assert not release.lines("npx")


def test_conflicting_tag_is_refused_before_any_deployment(release: Release) -> None:
    (release.state / "remote_tag").write_text("2" * 40)
    result = release.run("publish")
    assert result.returncode != 0
    assert not release.lines("npx")
    assert not release.lines("gh")


def test_ready_pages_artifacts_need_no_runtime_build(release: Release) -> None:
    release.set_run("browser-pages.yml", "203 completed success")
    result = release.run("package")
    assert result.returncode == 0, result.stderr
    assert not release.lines("gh workflow run")
    assert len(release.lines("gh run download 203")) == 2


def test_expired_package_is_rebuilt(release: Release) -> None:
    release.set_run("browser-pages.yml", "203 completed success")
    (release.state / "expired").touch()
    result = release.run("package")
    assert result.returncode == 0, result.stderr
    assert len(release.lines("gh run download 202")) == 2


def test_publication_can_resume_after_push_without_moving_the_tag(release: Release) -> None:
    failure = release.state / "fail_create"
    failure.touch()
    assert release.run("publish").returncode != 0
    failure.unlink()
    result = release.run("publish")
    assert result.returncode == 0, result.stderr
    assert len(release.lines("push")) == 1
    assert len(release.lines("npx")) == 2
    assert (release.state / "released").exists()
