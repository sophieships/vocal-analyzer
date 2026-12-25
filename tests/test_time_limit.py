"""A hung test fails by itself, with every thread's stack, and the rest of the run finishes."""

import os
import subprocess
import sys
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"

HUNG_SUITE = """
import threading

import pytest


@pytest.mark.parametrize("n", range(4))
def test_passes(n):
    pass


def background_wait(event):
    event.wait()


def test_hangs():
    event = threading.Event()
    threading.Thread(target=background_wait, args=(event,), daemon=True).start()
    event.wait()
"""


def test_hung_test_fails_alone_and_prints_every_thread(tmp_path: Path) -> None:
    (tmp_path / "test_hung_suite.py").write_text(HUNG_SUITE)
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    result = subprocess.run(
        [
            *(sys.executable, "-m", "pytest", "test_hung_suite.py"),
            *("-c", str(PYPROJECT), "--rootdir", str(tmp_path), "-p", "no:cacheprovider"),
            *("--timeout=4", "-o", "faulthandler_timeout=2", "-n", "2", "--dist", "loadgroup"),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "1 failed, 4 passed" in output
    assert "FAILED test_hung_suite.py::test_hangs" in output
    assert "in background_wait" in output
    assert "node down" not in output


def test_stacks_are_printed_before_the_limit_fails_the_test() -> None:
    options = tomllib.loads(PYPROJECT.read_text())["tool"]["pytest"]["ini_options"]
    assert 0 < options["faulthandler_timeout"] < options["timeout"]
    assert options["timeout_method"] == "signal"
