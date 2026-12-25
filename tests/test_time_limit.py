"""A hung test fails, with every thread's stack, and never holds the run open."""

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


# The limit interrupts result(), then leaving the pool joins the thread that never ends.
HELD_SUITE = """
import threading
from concurrent.futures import ThreadPoolExecutor


def test_held_by_a_thread():
    event = threading.Event()
    with ThreadPoolExecutor() as pool:
        pool.submit(event.wait).result()
"""


def run_suite(tmp_path: Path, source: str, *limits: str) -> tuple[int, str]:
    (tmp_path / "test_hung_suite.py").write_text(source)
    env = {key: value for key, value in os.environ.items() if not key.startswith("PYTEST_")}
    result = subprocess.run(
        [
            *(sys.executable, "-m", "pytest", "test_hung_suite.py"),
            *("-c", str(PYPROJECT), "--rootdir", str(tmp_path), "-p", "no:cacheprovider"),
            *("-n", "2", "--dist", "loadgroup", "--max-worker-restart=0", *limits),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    return result.returncode, result.stdout + result.stderr


def test_hung_test_fails_alone_and_prints_every_thread(tmp_path: Path) -> None:
    returncode, output = run_suite(tmp_path, HUNG_SUITE, "--timeout=2")
    assert returncode == 1, output
    assert "1 failed, 4 passed" in output
    assert "FAILED test_hung_suite.py::test_hangs" in output
    assert "in background_wait" in output
    assert "node down" not in output


def test_hang_the_limit_cannot_interrupt_ends_the_run_and_is_named(tmp_path: Path) -> None:
    returncode, output = run_suite(
        tmp_path, HELD_SUITE, "--timeout=2", "-o", "faulthandler_timeout=4"
    )
    assert returncode == 1, output
    assert "FAILED test_hung_suite.py::test_held_by_a_thread" in output


def test_the_process_ends_only_after_the_limit_had_its_chance() -> None:
    options = tomllib.loads(PYPROJECT.read_text())["tool"]["pytest"]["ini_options"]
    assert 0 < options["timeout"] < options["faulthandler_timeout"]
    assert options["faulthandler_exit_on_timeout"] is True
    assert options["timeout_method"] == "signal"
