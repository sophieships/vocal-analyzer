"""A crashed xdist worker ends the run instead of leaving it waiting forever."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CRASHING_SUITE = """
import os

import pytest


@pytest.mark.parametrize("index", range(60))
def test_one(index):
    if index == 7:
        os.abort()
"""


def test_a_crashed_worker_ends_the_run_and_is_named(tmp_path: Path) -> None:
    suite = tmp_path / "test_crash.py"
    suite.write_text(CRASHING_SUITE, encoding="utf-8")
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("PYTEST_")
    }

    # Without a restart limit the replacement worker waits for a test it never receives,
    # so this run would last until the timeout.
    finished = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-c",
            str(REPO_ROOT / "pyproject.toml"),
            "--rootdir",
            str(tmp_path),
            "-p",
            "no:cacheprovider",
            "-n",
            "4",
            "--dist",
            "loadgroup",
            str(suite),
        ],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )

    assert finished.returncode == 1, finished.stdout + finished.stderr
    assert "test_one[7]" in finished.stdout
