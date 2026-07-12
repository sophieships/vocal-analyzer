"""Exit-code contract tests for scripts/sync_agents.sh --check.

CI relies on `--check` exiting non-zero on drift; a regression that made it
exit 0 would silently neutralize the AGENTS.md sync gate, so the failure
branches are pinned here against a throwaway git repo.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "sync_agents.sh"


@pytest.fixture()
def script_repo(tmp_path: Path) -> Path:
    """A throwaway git repo containing a copy of sync_agents.sh."""
    subprocess.run(
        ["git", "init", "--quiet", str(tmp_path)], check=True, capture_output=True
    )
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    shutil.copy(_SCRIPT, scripts_dir / "sync_agents.sh")
    (tmp_path / "CLAUDE.md").write_text("guidance\n")
    return tmp_path


def _check(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "scripts/sync_agents.sh", *args],
        cwd=repo,
        capture_output=True,
        text=True,
    )


def test_check_passes_when_in_sync(script_repo: Path) -> None:
    (script_repo / "AGENTS.md").write_text("guidance\n")

    result = _check(script_repo, "--check")

    assert result.returncode == 0, result.stderr


def test_check_fails_on_drift(script_repo: Path) -> None:
    (script_repo / "AGENTS.md").write_text("stale guidance\n")

    result = _check(script_repo, "--check")

    assert result.returncode == 1
    assert "out of sync" in result.stderr
    # --check must never rewrite the drifted file.
    assert (script_repo / "AGENTS.md").read_text() == "stale guidance\n"


def test_check_fails_when_agents_md_missing(script_repo: Path) -> None:
    result = _check(script_repo, "--check")

    assert result.returncode == 1
    assert not (script_repo / "AGENTS.md").exists()


def test_unknown_argument_is_a_usage_error(script_repo: Path) -> None:
    result = _check(script_repo, "--bogus")

    assert result.returncode == 2
    assert "Usage" in result.stderr


def test_default_mode_still_syncs(script_repo: Path) -> None:
    (script_repo / "AGENTS.md").write_text("stale guidance\n")

    result = _check(script_repo)

    assert result.returncode == 0, result.stderr
    assert (script_repo / "AGENTS.md").read_text() == "guidance\n"
